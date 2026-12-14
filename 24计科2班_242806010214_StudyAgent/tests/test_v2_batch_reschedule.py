from __future__ import annotations

import json
from datetime import date

from agent.llm import AssistantMessage, ToolCall
from agent.prompts import build_system_prompt
from app import create_app
from auth.context import TenantContext
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TenantTaskRepository


def test_v2_prompt_advertises_write_tools_and_no_stale_boundary():
    v2 = build_system_prompt(date(2026, 12, 14), v2=True)
    for name in ("reschedule_task", "update_task", "complete_task", "delete_task", "set_reminder", "list_reminders"):
        assert name in v2
    assert "没有删除、修改" not in v2
    v1 = build_system_prompt(date(2026, 12, 14))
    assert "没有删除、修改" in v1


class MultiRescheduleLLM:
    model = "fake-multi"

    def __init__(self, reschedules):
        self.reschedules = reschedules
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AssistantMessage(content=None, tool_calls=[
                ToolCall(id=f"c{i}", name="reschedule_task", arguments=json.dumps(item, ensure_ascii=False))
                for i, item in enumerate(self.reschedules)
            ])
        return AssistantMessage(content="已生成待确认提案，请在卡片上确认。")


def test_multi_reschedule_calls_merge_into_one_proposal_and_confirm_all(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-MULTI")
    conn = connect(db_path)
    try:
        repo = TenantTaskRepository(conn, TenantContext(1, 1))
        tasks = [repo.create(title=f"待延期任务{i}", course="测试课程", due_at=f"2026-12-1{i}") for i in (5, 6, 7)]
    finally:
        conn.close()
    reschedules = [{"task_id": t.task_id, "new_due_at": f"2026-12-2{i}"} for i, t in enumerate(tasks, start=5)]
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=MultiRescheduleLLM(reschedules))
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "批量延期"}).get_json()["session"]["session_id"]

    first = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "把未完成任务都延期"})
    assert first.status_code == 200
    proposal = first.get_json()["proposal"]
    assert proposal is not None and proposal["operation"] == "reschedule"
    assert len(proposal["items"]) == 3
    assert len({item["payload"]["task_id"] for item in proposal["items"]}) == 3

    confirmed = client.post(f"/api/v2/proposals/{proposal['proposal_id']}/confirm", headers=headers, json={"session_id": session_id})
    assert confirmed.status_code == 200
    results = confirmed.get_json()["result"]["results"]
    assert len(results) == 3

    conn = connect(db_path)
    try:
        repo = TenantTaskRepository(conn, TenantContext(1, 1))
        for i, t in enumerate(tasks):
            assert repo.get(t.task_id).due_at == f"2026-12-2{i + 5}"
    finally:
        conn.close()

    calls = client.get("/api/v2/tool-calls").get_json()
    reschedules = [c for c in calls["items"] if c["name"] == "reschedule_task"]
    assert sum(1 for c in reschedules if c["status"] == "pending") == 3
    assert sum(1 for c in reschedules if c["status"] == "ok") == 3
    pending_only = client.get("/api/v2/tool-calls?status=pending").get_json()["items"]
    assert pending_only and all(c["status"] == "pending" for c in pending_only)
    ok_only = client.get("/api/v2/tool-calls?status=ok").get_json()["items"]
    assert ok_only and all(c["status"] == "ok" for c in ok_only)
