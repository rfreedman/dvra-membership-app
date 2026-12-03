"""Login account CRUD for the consolidated users table (admin/manager/readonly)."""

from __future__ import annotations

import sqlite3

from dvra.auth import ROLE_ADMIN, ROLE_MANAGER, ROLE_READONLY
from dvra.passwords import hash_password

VALID_ROLES = (ROLE_ADMIN, ROLE_MANAGER, ROLE_READONLY)


def normalize_display_name(display_name: str | None) -> str | None:
    dn = display_name.strip() if display_name and display_name.strip() else None
    return dn


class AccountRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def list_by_role(self, role: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, username, display_name FROM users"
            " WHERE role = ? ORDER BY username ASC",
            (role,),
        ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": int(r["id"]),
                    "username": str(r["username"]),
                    "display_name": normalize_display_name(r["display_name"]),
                }
            )
        return out

    def get_role(self, user_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT role FROM users WHERE id = ? LIMIT 1", (user_id,)
        ).fetchone()
        return str(row["role"]) if row is not None else None

    def create(self, username: str, raw_password: str, display_name: str | None, role: str) -> None:
        if role not in VALID_ROLES:
            raise ValueError(f"Invalid role: {role}")
        self.conn.execute(
            "INSERT INTO users (username, password_hash, display_name, role) VALUES (?, ?, ?, ?)",
            (
                username.strip(),
                hash_password(raw_password),
                normalize_display_name(display_name),
                role,
            ),
        )
        self.conn.commit()

    def update_password(self, user_id: int, raw_password: str) -> None:
        self.conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(raw_password), user_id),
        )
        self.conn.commit()

    def update_display_name(self, user_id: int, display_name: str | None) -> None:
        self.conn.execute(
            "UPDATE users SET display_name = ? WHERE id = ?",
            (normalize_display_name(display_name), user_id),
        )
        self.conn.commit()

    def delete_or_fail(self, user_id: int) -> None:
        role = self.get_role(user_id)
        if role is None:
            raise RuntimeError("Account not found.")
        if role == ROLE_ADMIN:
            cnt = int(
                self.conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = ?", (ROLE_ADMIN,)
                ).fetchone()[0]
            )
            if cnt <= 1:
                raise RuntimeError("Cannot delete the only administrator account.")
        self.conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.conn.commit()