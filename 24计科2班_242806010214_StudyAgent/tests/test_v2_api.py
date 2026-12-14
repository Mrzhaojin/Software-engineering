from __future__ import annotations

from app import create_app
from auth.context import TenantContext
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TenantTaskRepository


def test_v2_session_reminder_notification_api(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-API")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path)
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200

    created = client.post("/api/v2/sessions", headers=headers, json={"title": "复习会话"})
    assert created.status_code == 200
    session_id = created.get_json()["session"]["session_id"]
    listed = client.get("/api/v2/sessions").get_json()
    assert any(item["session_id"] == session_id for item in listed["items"])

    conn = connect(db_path)
    try:
        task = TenantTaskRepository(conn, TenantContext(1, 1)).create(
            title="复习数据库", course="数据库", due_at="2026-12-30"
        )
    finally:
        conn.close()

    reminder = client.post("/api/v2/reminders", headers=headers, json={"task_id": task.task_id, "remind_at": "2020-01-01T00:00:00Z"})
    assert reminder.status_code == 200
    scan = client.post("/api/v2/reminders/scan", headers=headers)
    assert scan.status_code == 200
    assert scan.get_json()["scan"]["notified_count"] >= 1

    inbox = client.get("/api/v2/notifications").get_json()
    assert inbox["ok"] is True
    assert inbox["unread"] >= 1
    assert inbox["items"][0]["title"].startswith("任务提醒")
    assert client.get("/api/v2/notifications/unread-count").get_json()["unread"] >= 1