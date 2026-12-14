from __future__ import annotations

from datetime import datetime, timezone

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from services.reminder_service import ReminderService


def test_reminder_accepts_local_offset_and_stores_utc(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-TZ")
    conn = connect(db_path)
    try:
        auth = AuthService(conn)
        user = auth.register("INV-TZ", "tz_user", "password123")
        ctx = TenantContext(user.tenant_id, user.user_id)
        task_id = conn.execute("INSERT INTO tasks(tenant_id, created_by, title, course, due_at, status) VALUES (?, ?, '时区测试', '测试', '2026-12-14', 'todo')", (ctx.tenant_id, ctx.user_id)).lastrowid
        reminder = ReminderService(conn, ctx).create_for_task(task_id, "2026-12-14T21:00:00+08:00")
        assert reminder.remind_at == "2026-12-14T13:00:00Z"
    finally:
        conn.close()
