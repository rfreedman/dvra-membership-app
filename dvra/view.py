"""Jinja2 templates."""

from __future__ import annotations

import hashlib
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from dvra import __version__
from dvra.http import app_base, url_for
from dvra.paths import STATIC_DIR, TEMPLATE_DIR

_env: Environment | None = None

# filename -> (mtime, fingerprint); re-hashed when the file changes so both
# per-request CGI and the long-running dev server always emit current URLs.
_fingerprints: dict[str, tuple[float, str]] = {}


def static_url(filename: str) -> str:
    """Versioned URL for a file in static/.

    The `?v=` fingerprint is derived from the file's content, so any edit
    produces a new URL and browsers fetch it immediately instead of serving
    a stale cached copy.
    """
    path = STATIC_DIR / filename
    try:
        mtime = path.stat().st_mtime
    except OSError:
        # Missing file: fall back to an unversioned URL (serving 404s anyway).
        return f"{app_base()}/static/{filename}"
    cached = _fingerprints.get(filename)
    if cached is None or cached[0] != mtime:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
        _fingerprints[filename] = (mtime, digest)
    else:
        digest = cached[1]
    return f"{app_base()}/static/{filename}?v={digest}"


def env() -> Environment:
    global _env
    if _env is None:
        _env = Environment(
            loader=FileSystemLoader(str(TEMPLATE_DIR)),
            autoescape=select_autoescape(["html", "xml"]),
        )
        _env.globals["url_for"] = url_for
        _env.globals["static_url"] = static_url
        _env.globals["app_version"] = __version__
    return _env


def render(name: str, **data: Any) -> str:
    return env().get_template(name).render(**data)


def wrap_html(
    content_html: str,
    title: str,
    *,
    authenticated: bool = False,
    active_nav: str = "",
    extra_head_html: str = "",
    extra_scripts_html: str = "",
    is_admin: bool = False,
    user_display_name: str = "",
) -> str:
    return render(
        "layout.html",
        title=title,
        content_html=content_html,
        authenticated=authenticated,
        is_admin=is_admin,
        user_display_name=user_display_name,
        active_nav=active_nav,
        extra_head_html=extra_head_html,
        extra_scripts_html=extra_scripts_html,
        base=app_base(),
    )
