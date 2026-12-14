from __future__ import annotations

import argparse
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from werkzeug.security import generate_password_hash

MIGRATIONS_DIR = Path(__file__).with_name("migrations")


def _apply_migrations(conn: sqlite3.Connection) -> list[str]:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))")
    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = path.stem
        exists = conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (version,)).fetchone()
        if exists:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
        applied.append(version)
    conn.commit()
    return applied


def _ensure_default_identity(conn: sqlite3.Connection, username: str, password: str, invite_code: str) -> dict[str, Any]:
    tenant = conn.execute("SELECT tenant_id, name FROM tenants LIMIT 1").fetchone()
    if tenant is None:
        cur = conn.execute("INSERT INTO tenants(name) VALUES ('默认工作区')")
        tenant_id = cur.lastrowid
        tenant_name = "默认工作区"
    else:
        tenant_id, tenant_name = tenant[0], tenant[1]

    user = conn.execute("SELECT user_id, username FROM users LIMIT 1").fetchone()
    created_user = False
    if user is None:
        cur = conn.execute(
            "INSERT INTO users(tenant_id, username, password_hash) VALUES (?, ?, ?)",
            (tenant_id, username, generate_password_hash(password)),
        )
        user_id = cur.lastrowid
        username = username
        created_user = True
    else:
        user_id, username = user[0], user[1]

    conn.execute(
        "INSERT OR IGNORE INTO memberships(tenant_id, user_id, role) VALUES (?, ?, 'owner')",
        (tenant_id, user_id),
    )
    conn.execute("UPDATE tasks SET tenant_id = ?, created_by = ? WHERE tenant_id IS NULL OR created_by IS NULL", (tenant_id, user_id))

    existing_invite = conn.execute("SELECT code FROM invite_codes LIMIT 1").fetchone()
    actual_invite = existing_invite[0] if existing_invite is not None else invite_code
    invite_created = False
    if invite_code and existing_invite is None:
        conn.execute(
            "INSERT INTO invite_codes(code, max_uses, used_count) VALUES (?, 1, 0)",
            (invite_code,),
        )
        actual_invite = invite_code
        invite_created = True
    conn.commit()
    return {
        "tenant_id": tenant_id,
        "tenant_name": tenant_name,
        "user_id": user_id,
        "username": username,
        "created_user": created_user,
        "invite_code": actual_invite,
        "invite_created": invite_created,
    }


def migrate(
    db_path: str | Path,
    *,
    username: str = "legacy",
    password: str | None = None,
    invite_code: str | None = None,
) -> dict[str, Any]:
    """Apply v2 migrations and create the default tenant/user.

    The migration is idempotent. If a password is not supplied and a new user
    is created, a random password is generated and returned once for the caller
    to print/store outside the database.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    generated_password = password is None
    password = password or secrets.token_urlsafe(12)
    invite_code = invite_code or secrets.token_urlsafe(6)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        applied = _apply_migrations(conn)
        identity = _ensure_default_identity(conn, username, password, invite_code)
        if identity["created_user"] and generated_password:
            identity["generated_password"] = password
        if applied:
            identity["applied_migrations"] = applied
        identity["db_path"] = str(path)
        return identity
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate StudyAgent to v2 (auth/tenant) and create default identity")
    parser.add_argument("--db", default="db/studyagent.db")
    parser.add_argument("--username", default="legacy")
    parser.add_argument("--password", default=None)
    parser.add_argument("--invite-code", default=None)
    args = parser.parse_args(argv)
    result = migrate(args.db, username=args.username, password=args.password, invite_code=args.invite_code)
    print("migration:", result.get("applied_migrations", []))
    print("tenant:", result["tenant_name"], result["tenant_id"])
    print("user:", result["username"], result["user_id"])
    print("invite code:", result["invite_code"])
    if result.get("generated_password"):
        print("INITIAL PASSWORD (save it now, not stored in plaintext):", result["generated_password"])
    print("db:", result["db_path"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
