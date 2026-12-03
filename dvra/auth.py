"""Login lookup and session roles (admin, manager, readonly)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import sqlite3

from dvra.passwords import verify_password

Role = Literal["admin", "manager", "readonly"]

ROLE_ADMIN: Role = "admin"
ROLE_MANAGER: Role = "manager"
ROLE_READONLY: Role = "readonly"

# Session marker set by apply_login; sessions without it predate the
# consolidated users table and are treated as logged out (their user_id
# pointed at a per-role table that no longer exists).
SESSION_AUTH_VERSION = 2


@dataclass(frozen=True)
class AuthUser:
    role: Role
    user_id: int
    username: str


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> AuthUser | None:
    user = username.strip()
    if user == "" or password == "":
        return None
    row = conn.execute(
        "SELECT id, password_hash, role FROM users WHERE username = ? LIMIT 1",
        (user,),
    ).fetchone()
    if row is not None and verify_password(password, str(row["password_hash"])):
        return AuthUser(str(row["role"]), int(row["id"]), user)
    return None


def apply_login(session: dict[str, Any], user: AuthUser) -> None:
    session.clear()
    session["auth_v"] = SESSION_AUTH_VERSION
    session["role"] = user.role
    session["user_id"] = user.user_id
    session["username"] = user.username


def is_logged_in(session: dict[str, Any]) -> bool:
    return current_role(session) is not None


def is_admin(session: dict[str, Any]) -> bool:
    return current_role(session) == ROLE_ADMIN


def is_read_only(session: dict[str, Any]) -> bool:
    return current_role(session) == ROLE_READONLY


def current_role(session: dict[str, Any]) -> Role | None:
    if session.get("auth_v") != SESSION_AUTH_VERSION:
        return None
    role = session.get("role")
    if role == ROLE_MANAGER and session.get("user_id") is not None:
        return ROLE_MANAGER
    if role == ROLE_READONLY and session.get("user_id") is not None:
        return ROLE_READONLY
    if role == ROLE_ADMIN and session.get("user_id") is not None:
        return ROLE_ADMIN
    return None


def display_name_for(conn: sqlite3.Connection, session: dict[str, Any]) -> str | None:
    """Display name for the logged-in user, or None when unset/unknown."""
    user_id = session.get("user_id")
    if session.get("auth_v") != SESSION_AUTH_VERSION or user_id is None:
        return None
    row = conn.execute(
        "SELECT display_name FROM users WHERE id = ? LIMIT 1",
        (int(user_id),),
    ).fetchone()
    if row is None:
        return None
    dn = row["display_name"]
    return str(dn).strip() if dn and str(dn).strip() else None


def is_admin_path(path: str) -> bool:
    return (
        path == "/admin"
        or path.startswith("/admin/")
        or path.startswith("/admins/")
        or path.startswith("/managers/")
        or path.startswith("/readonly-users/")
    )


def is_read_only_allowed(method: str, path: str) -> bool:
    """True when a read-only session may perform this request."""
    if method == "GET":
        return path != "/members/new"
    if method != "POST":
        return False
    return path in (
        "/",
        "/members/session-touch",
        "/change-password",
        "/reports/payments",
        "/reports/keyholders",
        "/reports/roster-by-name",
        "/reports/roster-by-callsign",
        "/reports/new-members",
        "/reports/paid-memberships",
        "/reports/unpaid-memberships",
        "/reports/membership",
    )