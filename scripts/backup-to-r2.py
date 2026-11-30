#!/usr/bin/env python3
"""Snapshot the membership SQLite DB and upload it to Cloudflare R2.

Stand-alone: Python 3.8+ standard library only — no pip installs, no boto3.
Safe to run while the CGI app is using the database: the snapshot is taken
through sqlite3's online backup API, never by copying the file mid-write.

Secrets live in ``.r2-secrets`` in the project root (gitignored, never deploy):

    R2_ACCOUNT_ID=...            # Cloudflare account ID
    R2_ACCESS_KEY_ID=...         # R2 API token (Access Key ID)
    R2_SECRET_ACCESS_KEY=...     # R2 API token (Secret Access Key)
    R2_BUCKET_NAME=...           # backups bucket
    R2_BACKUP_KEEP=14            # optional: archives to keep in R2 (default 14)
    R2_PREFIX=dvra-membership/   # optional: key prefix (default shown)

Cron example (DreamHost):

    17 3 * * * cd /home/dvra/membership-app && python3 scripts/backup-to-r2.py

Logs append to backup/backup.log and stderr.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SECRETS_PATH = ROOT_DIR / ".r2-secrets"
DB_PATH = ROOT_DIR / "var" / "dvra_membership.sqlite"
BACKUP_DIR = ROOT_DIR / "backup"
LOG_PATH = BACKUP_DIR / "backup.log"

ARCHIVE_GLOB = "dvra_membership_*.sqlite.gz"
DEFAULT_KEEP = 14
DEFAULT_PREFIX = ""
S3_XML_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"

logger = logging.getLogger("backup_to_r2")


# --- secrets ---------------------------------------------------------------

def load_secrets() -> None:
    """Read KEY=VALUE lines from .r2-secrets into the environment."""
    if not SECRETS_PATH.is_file():
        raise RuntimeError(f"Missing secrets file: {SECRETS_PATH}")
    for raw in SECRETS_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and value:
            os.environ.setdefault(key, value)


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required (set it in {SECRETS_PATH.name})")
    return value


def int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer, got {raw!r}")
    if value < 1:
        raise RuntimeError(f"{name} must be >= 1, got {value}")
    return value


# --- logging -----------------------------------------------------------------

def setup_logging() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for handler in (logging.FileHandler(LOG_PATH, encoding="utf-8"),
                    logging.StreamHandler(sys.stderr)):
        handler.setFormatter(formatter)
        logger.addHandler(handler)


# --- snapshot ------------------------------------------------------------------

def create_snapshot() -> tuple[Path, bytes]:
    """Consistent gzipped snapshot of the live database (safe mid-write)."""
    if not DB_PATH.is_file():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    archive_path = BACKUP_DIR / f"dvra_membership_{timestamp}.sqlite.gz"

    source = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            snapshot = Path(tmp_dir) / "snapshot.sqlite"
            target = sqlite3.connect(str(snapshot))
            try:
                source.backup(target)  # online, transactionally consistent
            finally:
                target.close()
            with open(snapshot, "rb") as src, gzip.open(archive_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
    finally:
        source.close()

    logger.info("Snapshot created: %s (%d bytes)", archive_path.name,
                archive_path.stat().st_size)
    return archive_path, archive_path.read_bytes()


# --- R2 client (SigV4 over stdlib, no boto3) ---------------------------------

def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


class R2:
    """Minimal S3-compatible client for Cloudflare R2."""

    def __init__(self, account_id: str, access_key_id: str, secret_access_key: str):
        self.host = f"{account_id}.r2.cloudflarestorage.com"
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key

    def request(self, method: str, path: str, query: str = "",
                body: bytes = b"") -> bytes:
        """One AWS-SigV4-signed request; returns the response body."""
        amz_date = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        date_stamp = amz_date[:8]
        payload_hash = hashlib.sha256(body).hexdigest()
        canonical_headers = (
            f"host:{self.host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            (method, path, query, canonical_headers, signed_headers, payload_hash)
        )
        scope = f"{date_stamp}/auto/s3/aws4_request"
        string_to_sign = "\n".join(
            ("AWS4-HMAC-SHA256", amz_date, scope,
             hashlib.sha256(canonical_request.encode("utf-8")).hexdigest())
        )
        signing_key = _hmac_sha256(
            _hmac_sha256(
                _hmac_sha256(
                    _hmac_sha256(("AWS4" + self.secret_access_key).encode("utf-8"),
                                 date_stamp),
                    "auto"),
                "s3"),
            "aws4_request",
        )
        signature = hmac.new(signing_key, string_to_sign.encode("utf-8"),
                             hashlib.sha256).hexdigest()
        url = f"https://{self.host}{path}" + (f"?{query}" if query else "")
        request = urllib.request.Request(url, data=body if body else None,
                                         method=method)
        request.add_header(
            "Authorization",
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}",
        )
        request.add_header("x-amz-date", amz_date)
        request.add_header("x-amz-content-sha256", payload_hash)
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(
                f"R2 {method} {path} failed: HTTP {exc.code} {detail}") from exc

    def list_keys(self, bucket: str, prefix: str) -> list[tuple[str, str]]:
        """(key, last_modified) pairs under prefix. Assumes < 1000 objects."""
        query = "list-type=2"
        if prefix:
            query += "&prefix=" + urllib.parse.quote(prefix, safe="")
        root = ET.fromstring(self.request("GET", f"/{bucket}", query=query))
        return [
            (elem.findtext(S3_XML_NS + "Key", default=""),
             elem.findtext(S3_XML_NS + "LastModified", default=""))
            for elem in root.findall(S3_XML_NS + "Contents")
        ]

    def delete_key(self, bucket: str, key: str) -> None:
        self.request("DELETE", f"/{bucket}/{urllib.parse.quote(key)}")


# --- prune -----------------------------------------------------------------------

def prune_remote(r2: R2, bucket: str, prefix: str, keep: int) -> None:
    keys = r2.list_keys(bucket, prefix)
    if len(keys) <= keep:
        logger.info("Remote backups (%d) within keep limit (%d)", len(keys), keep)
        return
    keys.sort(key=lambda item: item[1])  # ISO-8601 stamps sort chronologically
    for key, _ in keys[:-keep]:
        r2.delete_key(bucket, key)
        logger.info("Deleted remote: %s", key)


def prune_local(keep: int) -> None:
    archives = sorted(BACKUP_DIR.glob(ARCHIVE_GLOB),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    for path in archives[keep:]:
        path.unlink()
        logger.info("Deleted local: %s", path.name)


# --- main --------------------------------------------------------------------------

def main() -> int:
    setup_logging()
    try:
        load_secrets()
        bucket = require_env("R2_BUCKET_NAME")
        prefix = os.environ.get("R2_PREFIX", "").strip() or DEFAULT_PREFIX
        keep = int_env("R2_BACKUP_KEEP", DEFAULT_KEEP)
        r2 = R2(require_env("R2_ACCOUNT_ID"),
                require_env("R2_ACCESS_KEY_ID"),
                require_env("R2_SECRET_ACCESS_KEY"))

        archive_path, body = create_snapshot()
        object_key = prefix + archive_path.name
        logger.info("Uploading to r2://%s/%s", bucket, object_key)
        r2.request("PUT", f"/{bucket}/{urllib.parse.quote(object_key)}", body=body)
        logger.info("Upload complete")

        prune_remote(r2, bucket, prefix, keep)
        prune_local(keep)
        logger.info("Backup finished (keep=%d, size=%d bytes)", keep, len(body))
        return 0
    except Exception as exc:
        logger.exception("Backup failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
