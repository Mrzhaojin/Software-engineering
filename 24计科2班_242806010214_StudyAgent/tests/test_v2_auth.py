from __future__ import annotations

import pytest

from auth.service import AuthError, AuthService
from db.connection import connect
from db.migrate import migrate


def make_auth(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-TEST")
    return connect(db_path)


def test_register_creates_personal_tenant_and_login(db_path):
    conn = make_auth(db_path)
    try:
        auth = AuthService(conn)
        identity = auth.register("INV-TEST", "alice", "password123")
        assert identity.username == "alice"
        assert identity.tenant_id != 1

        logged = auth.login("alice", "password123")
        assert logged.user_id == identity.user_id
        assert logged.tenant_id == identity.tenant_id

        row = conn.execute("SELECT password_hash FROM users WHERE user_id=?", (identity.user_id,)).fetchone()
        assert row[0] != "password123"
        assert conn.execute("SELECT role FROM memberships WHERE user_id=?", (identity.user_id,)).fetchone()[0] == "owner"
        assert conn.execute("SELECT used_count FROM invite_codes WHERE code='INV-TEST'").fetchone()[0] == 1
    finally:
        conn.close()


def test_register_rejects_bad_invite_and_duplicate_username(db_path):
    conn = make_auth(db_path)
    try:
        auth = AuthService(conn)
        with pytest.raises(AuthError) as bad:
            auth.register("NOPE", "alice", "password123")
        assert bad.value.code == "INVALID_INVITE"

        auth.register("INV-TEST", "alice", "password123")
        second_code = auth.create_invite(max_uses=1)
        with pytest.raises(AuthError) as dup:
            auth.register(second_code, "alice", "password456")
        assert dup.value.code == "USERNAME_TAKEN"
    finally:
        conn.close()


def test_login_rejects_wrong_password(db_path):
    conn = make_auth(db_path)
    try:
        auth = AuthService(conn)
        auth.register("INV-TEST", "alice", "password123")
        with pytest.raises(AuthError) as exc:
            auth.login("alice", "wrong-password")
        assert exc.value.code == "INVALID_CREDENTIALS"
    finally:
        conn.close()
