from __future__ import annotations

import json

from agent.llm import AssistantMessage, ToolCall
from app import create_app
from auth.context import TenantContext
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TenantTaskRepository


class HallucinateThenDeleteLLM:
    model = "fake-hallucinate-delete"

    def __init__(self, task_id):
        self.task_id = task_id
        self.calls = 0
        self.saw_guard = False

    def chat(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AssistantMessage(content="已生成待确认提案，请在卡片上确认删除该任务。")
        if self.calls == 2:
            self.saw_guard = any("内部校验" in (m.get("content") or "") for m in messages)
            return AssistantMessage(content=None, tool_calls=[ToolCall(id="c1", name="delete_task", arguments=json.dumps({"task_id": self.task_id}))])
        return AssistantMessage(content="已生成待确认提案，请在卡片上确认删除任务。")


class AlwaysHallucinateLLM:
    model = "fake-always-hallucinate"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        return AssistantMessage(content="已生成待确认提案，请在卡片上确认删除任务 999。")


def _app(db_path, llm, monkeypatch):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-DEL")
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret")
    app = create_app(db_path=db_path, llm=llm)
    client = app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"}).status_code == 200
    return client, headers


def _completed_task(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-DEL")
    conn = connect(db_path)
    try:
        repo = TenantTaskRepository(conn, TenantContext(1, 1))
        task = repo.create(title="待删除的已完成任务", course="软件工程", due_at="2026-12-21")
        repo.complete(task.task_id)
        return task.task_id
    finally:
        conn.close()


def test_hallucinated_delete_claim_is_retried_and_card_created(db_path, monkeypatch):
    task_id = _completed_task(db_path)
    llm = HallucinateThenDeleteLLM(task_id)
    client, headers = _app(db_path, llm, monkeypatch)
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "删除恢复"}).get_json()["session"]["session_id"]

    resp = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "帮我把已完成的任务删掉"})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert llm.saw_guard is True
    assert payload["proposal"] is not None
    assert payload["proposal"]["operation"] == "delete"
    assert payload["proposal"]["items"][0]["payload"]["task_id"] == task_id

    confirmed = client.post(f"/api/v2/proposals/{payload['proposal']['proposal_id']}/confirm", headers=headers, json={"session_id": session_id})
    assert confirmed.status_code == 200
    conn = connect(db_path)
    try:
        repo = TenantTaskRepository(conn, TenantContext(1, 1))
        try:
            repo.get(task_id)
            raise AssertionError("task should be deleted")
        except Exception as exc:
            assert getattr(exc, "code", "") == "TASK_NOT_FOUND"
    finally:
        conn.close()
    calls = client.get("/api/v2/tool-calls").get_json()["items"]
    deletes = [c for c in calls if c["name"] == "delete_task"]
    assert {c["status"] for c in deletes} == {"pending", "ok"}


def test_persistent_hallucination_returns_truthful_warning_and_no_card(db_path, monkeypatch):
    task_id = _completed_task(db_path)
    llm = AlwaysHallucinateLLM()
    client, headers = _app(db_path, llm, monkeypatch)
    session_id = client.post("/api/v2/sessions", headers=headers, json={"title": "幻觉拦截"}).get_json()["session"]["session_id"]
    resp = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "删除任务"})
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["proposal"] is None
    assert "没有生成可确认的提案" in payload["reply"]
    assert llm.calls == 2
    detail = client.get(f"/api/v2/sessions/{session_id}").get_json()
    joined = " ".join(m["content"] for m in detail["messages"] if m["role"] == "assistant")
    assert "已生成待确认提案" not in joined

    # 没有待确认提案时输入“确认”，明确不执行写入，且不调用 LLM
    calls_before = llm.calls
    confirm = client.post("/api/v2/chat", headers=headers, json={"session_id": session_id, "message": "确认"})
    assert confirm.status_code == 200
    assert "没有待确认的提案" in confirm.get_json()["reply"]
    assert llm.calls == calls_before
    conn = connect(db_path)
    try:
        assert TenantTaskRepository(conn, TenantContext(1, 1)).get(task_id).status == "done"
    finally:
        conn.close()
