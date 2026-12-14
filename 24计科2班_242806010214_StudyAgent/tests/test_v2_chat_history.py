from __future__ import annotations

from agent.llm import AssistantMessage, ToolCall
from app import create_app
from db.migrate import migrate


class HistoryValidatingLLM:
    model = "fake-validating"

    def __init__(self):
        self.calls = 0
        self.invalid = []

    def chat(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AssistantMessage(content=None, tool_calls=[ToolCall(id="call-1", name="get_tasks", arguments="{}")])
        if self.calls == 2:
            return AssistantMessage(content="我已查询待办。")
        # 第二轮：历史里不能出现孤立的 tool 消息或空 assistant 消息
        for m in messages:
            if m.get("role") == "tool" or (m.get("role") == "assistant" and not (m.get("content") or "").strip()):
                self.invalid.append(m)
        return AssistantMessage(content="第二轮正常响应。")


def test_second_turn_history_has_no_orphan_tool_messages(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-HIST")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    llm = HistoryValidatingLLM()
    app = create_app(db_path=db_path, llm=llm)
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "历史校验"}).get_json()["session"]["session_id"]

    first = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "看看待办"})
    assert first.status_code == 200
    assert first.get_json()["reply"] == "我已查询待办。"

    second = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "再查一次"})
    assert second.status_code == 200
    assert second.get_json()["reply"] == "第二轮正常响应。"
    assert llm.invalid == []

    # 独立工具调用页 + 跨会话查询接口
    calls = client.get("/api/v2/tool-calls").get_json()
    assert calls["ok"] is True
    assert calls["count"] >= 1
    assert calls["items"][0]["name"] == "get_tasks"
    assert calls["items"][0]["session_title"] == "历史校验"
    assert client.get("/v2/tools").status_code == 200
