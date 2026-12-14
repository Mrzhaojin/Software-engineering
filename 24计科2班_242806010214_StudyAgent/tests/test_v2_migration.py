from __future__ import annotations

from db.connection import connect
from db.migrate import migrate


def test_v2_migration_preserves_v1_tasks_and_creates_identity(db_path):
    result = migrate(
        db_path,
        username="legacy",
        password="test-pass",
        invite_code="INV-TEST",
    )
    assert result["created_user"] is True
    assert "0001_v2_auth_tenant" in result["applied_migrations"]
    assert "0002_v2_task_archive" in result["applied_migrations"]
    assert result["invite_code"] == "INV-TEST"

    conn = connect(db_path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("tenants", "users", "memberships", "invite_codes", "sessions", "messages", "tool_calls", "proposals", "proposal_items", "reminders", "notifications", "user_preferences"):
            assert table in tables
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM tasks WHERE tenant_id IS NULL").fetchone()[0] == 0
        user = conn.execute("SELECT user_id, password_hash FROM users WHERE username='legacy'").fetchone()
        assert user is not None
        assert user[1] != "test-pass"
        assert conn.execute("SELECT role FROM memberships WHERE user_id=?", (user[0],)).fetchone()[0] == "owner"
    finally:
        conn.close()


def test_v2_migration_is_idempotent(db_path):
    migrate(db_path, username="legacy", password="test-pass", invite_code="INV-1")
    second = migrate(db_path, username="legacy", password="other", invite_code="INV-2")
    assert second.get("applied_migrations") is None

    conn = connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM invite_codes").fetchone()[0] == 1
    finally:
        conn.close()
