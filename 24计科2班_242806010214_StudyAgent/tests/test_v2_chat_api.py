from __future__ import annotations

from agent.llm import AssistantMessage
from app import create_app
from db.migrate import migrate


class FakeLLM:
    model = "fake-model"

    def chat(self, messages, tools):
        return AssistantMessage(content="收到，我会继续跟进。")


def test_v2_chat_persists_messages_and_returns_reply(db_path, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-CHAT")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=FakeLLM())
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200

    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "持久化测试"}).get_json()["session"]["session_id"]
    response = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "你好"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["reply"] == "收到，我会继续跟进。"

    detail = client.get(f"/api/v2/sessions/{session_id}").get_json()
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "你好"