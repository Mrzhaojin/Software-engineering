from __future__ import annotations

import json

from agent.llm import AssistantMessage, ToolCall
from app import create_app
from auth.context import TenantContext
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TenantTaskRepository
from services.reminder_service import ReminderService
from services.session_service import SessionService
from services.v2_chat import PersistentSessionAdapter


class StaleThenCancelLLM:
    model = "fake-stale-cancel"

    def __init__(self, reminder_id):
        self.reminder_id = reminder_id
        self.calls = 0
        self.saw_guard = False
        self.saw_list_result = False

    def chat(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AssistantMessage(content="任务 5 目前有 3 条提醒，2 条已发送、1 条已取消，没有待触发的提醒。")
        if self.calls == 2:
            self.saw_guard = any("内部校验" in (m.get("content") or "") for m in messages)
            return AssistantMessage(content=None, tool_calls=[ToolCall(id="c1", name="list_reminders", arguments="{}")])
        if self.calls == 3:
            self.saw_list_result = any(m.get("role") == "tool" and "pending" in (m.get("content") or "") for m in messages)
            return AssistantMessage(content=None, tool_calls=[ToolCall(id="c2", name="cancel_reminder", arguments=json.dumps({"reminder_id": self.reminder_id}))])
        return AssistantMessage(content="已生成待确认提案，请在卡片上确认取消提醒。")


class AlwaysStaleReminderLLM:
    model = "fake-always-stale"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        return AssistantMessage(content="目前没有待触发的提醒，无需取消。")


def _setup(db_path, llm, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-CANCEL")
    conn = connect(db_path)
    try:
        repo = TenantTaskRepository(conn, TenantContext(1, 1))
        task = repo.create(title="提醒取消测试", course="测试", due_at="2026-12-20")
        reminder = ReminderService(conn, TenantContext(1, 1)).create_for_task(task.task_id, "2026-12-21T01:00:00Z")
    finally:
        conn.close()
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=llm)
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    return client, headers, reminder.reminder_id


def test_stale_reminder_answer_is_retried_and_cancel_proposal_created(db_path, monkeypatch):
    llm = StaleThenCancelLLM(reminder_id=1)
    # reminder_id is assigned by the DB; create first, then set on LLM
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-CANCEL")
    conn = connect(db_path)
    try:
        task = TenantTaskRepository(conn, TenantContext(1, 1)).create(title="提醒取消测试", course="测试", due_at="2026-12-20")
        reminder = ReminderService(conn, TenantContext(1, 1)).create_for_task(task.task_id, "2026-12-21T01:00:00Z")
        llm.reminder_id = reminder.reminder_id
    finally:
        conn.close()
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=llm)
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "取消提醒"}).get_json()["session"]["session_id"]

    resp = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "取消复习链表基本操作的提醒"})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert llm.saw_guard is True and llm.saw_list_result is True
    assert payload["proposal"] is not None
    assert payload["proposal"]["operation"] == "cancel_reminder"
    assert payload["proposal"]["items"][0]["payload"]["reminder_id"] == llm.reminder_id
    assert "没有待触发" not in payload["reply"]

    confirmed = client.post(f"/api/v2/proposals/{payload['proposal']['proposal_id']}/confirm", headers=headers, json={"session_id": session_id})
    assert confirmed.status_code == 200
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT status FROM reminders WHERE reminder_id=?", (llm.reminder_id,)).fetchone()
        assert row[0] == "cancelled"
    finally:
        conn.close()
    calls = client.get("/api/v2/tool-calls").get_json()["items"]
    names = [c["name"] for c in calls]
    assert "list_reminders" in names and "cancel_reminder" in names


def test_persistent_stale_reminder_reply_is_blocked(db_path, monkeypatch):
    llm = AlwaysStaleReminderLLM()
    client, headers, reminder_id = _setup(db_path, llm, monkeypatch)
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "陈旧提醒"}).get_json()["session"]["session_id"]
    resp = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "取消这个提醒"})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["proposal"] is None
    assert "没有查询或取消任何提醒" in payload["reply"]
    assert llm.calls == 2
    detail = client.get(f"/api/v2/sessions/{session_id}").get_json()
    joined = " ".join(m["content"] for m in detail["messages"] if m["role"] == "assistant")
    assert "没有待触发" not in joined
    conn = connect(db_path)
    try:
        assert conn.execute("SELECT status FROM reminders WHERE reminder_id=?", (reminder_id,)).fetchone()[0] == "pending"
    finally:
        conn.close()


def test_history_replay_skips_proposal_and_confirmation_artifacts(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-HIST2")
    conn = connect(db_path)
    try:
        ctx = TenantContext(1, 1)
        svc = SessionService(conn, ctx)
        sid = svc.create_session("历史过滤")["session_id"]
        svc.append_message(sid, "user", "帮我加个待办")
        svc.append_message(sid, "assistant", "已生成待确认提案（提案 ID：P-ABC1234567），请在卡片上确认。")
        svc.append_message(sid, "user", "确认")
        svc.append_message(sid, "assistant", "已确认并执行：完成任务（任务 #1）。")
        svc.append_message(sid, "assistant", "好的，已记录。")
        svc.append_message(sid, "user", "再帮我看看待办")
        history = PersistentSessionAdapter(conn, ctx).history(sid)
        assert [m["content"] for m in history] == ["帮我加个待办", "好的，已记录。", "再帮我看看待办"]
    finally:
        conn.close()
