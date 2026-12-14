from __future__ import annotations

import json

from agent.llm import AssistantMessage, ToolCall
from app import create_app
from db.migrate import migrate


class ProposalLLM:
    model = "fake-proposal"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AssistantMessage(content=None, tool_calls=[ToolCall(
                id="call-create", name="create_task",
                arguments=json.dumps({"title": "数据库实验六", "course": "数据库", "due_at": "2026-12-20", "priority": "high"}, ensure_ascii=False),
            )])
        return AssistantMessage(content="已生成待确认提案，请在卡片上确认。")


def test_pending_proposal_survives_and_typed_confirm_executes(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-CONF")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=ProposalLLM())
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "确认测试"}).get_json()["session"]["session_id"]

    first = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "加待办"})
    assert first.status_code == 200
    proposal = first.get_json()["proposal"]
    assert proposal is not None and proposal["status"] == "proposed"
    latest = client.get(f"/api/v2/proposals/latest?session_id={session_id}").get_json()["proposal"]
    assert latest["proposal_id"] == proposal["proposal_id"]
    assert client.get("/api/v2/tasks").get_json()["count"] == 4  # 仅 legacy 原任务，尚未写入

    confirmed = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "确认"})
    assert confirmed.status_code == 200
    assert "已确认并执行" in confirmed.get_json()["reply"]
    tasks = client.get("/api/v2/tasks").get_json()
    assert tasks["count"] == 5
    assert any(t["title"] == "数据库实验六" for t in tasks["items"])


def test_confirm_api_endpoint_returns_serialized_task(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-CONF2")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=ProposalLLM())
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "卡片确认"}).get_json()["session"]["session_id"]
    first = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "加待办"})
    proposal_id = first.get_json()["proposal"]["proposal_id"]
    confirmed = client.post(f"/api/v2/proposals/{proposal_id}/confirm", headers=headers, json={"session_id": session_id})
    assert confirmed.status_code == 200
    task = confirmed.get_json()["result"]["task"]
    assert task["title"] == "数据库实验六"
    assert task["due_at"] == "2026-12-20"
    assert client.get("/api/v2/tasks").get_json()["count"] == 5
    calls = client.get("/api/v2/tool-calls").get_json()["items"]
    creates = [c for c in calls if c["name"] == "create_task"]
    assert sum(1 for c in creates if c["status"] == "pending") == 1
    assert sum(1 for c in creates if c["status"] == "ok") == 1
