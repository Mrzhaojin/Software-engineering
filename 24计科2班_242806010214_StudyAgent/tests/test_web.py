from __future__ import annotations

import json
from datetime import date

from agent.llm import AssistantMessage, ToolCall
from agent.logger import JsonlLogger
from agent.session import SessionStore
from app import create_app
from db.connection import connect

TODAY = date(2026, 11, 6)

NEW_TASK = {
    "title": "完成软件工程用例作业",
    "course": "软件工程",
    "due_at": "2026-11-13",
    "priority": "high",
}


class ScriptedLLM:
    model = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)

    def chat(self, messages, tools):
        if not self.responses:
            raise AssertionError("no scripted response left")
        return self.responses.pop(0)


def call(name: str, arguments: dict, call_id: str) -> ToolCall:
    return ToolCall(id=call_id, name=name, arguments=json.dumps(arguments, ensure_ascii=False))


def assistant(content=None, calls=None) -> AssistantMessage:
    return AssistantMessage(content=content, tool_calls=calls or [])


def count_tasks(db_path) -> int:
    conn = connect(db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()


def make_client(llm, db_path, store, test_tmp):
    app = create_app(
        llm=llm,
        db_path=db_path,
        confirmations=store,
        sessions=SessionStore(),
        logger=JsonlLogger(test_tmp / "web.jsonl"),
        today_provider=lambda: TODAY,
    )
    app.config.update(TESTING=True)
    return app.test_client(), app


def test_index_renders(db_path, store, test_tmp):
    client, _ = make_client(ScriptedLLM([]), db_path, store, test_tmp)
    response = client.get("/")
    assert response.status_code == 200
    assert "StudyAgent" in response.get_data(as_text=True)


def test_chat_then_confirm_writes_task(db_path, store, test_tmp):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="已登记为待确认提案，请在卡片上确认。"),
            assistant(calls=[call("create_task", NEW_TASK, "c2")]),
            assistant(content="已创建，task_id=5。"),
        ]
    )
    client, _ = make_client(llm, db_path, store, test_tmp)

    response = client.post(
        "/api/chat",
        json={"session_id": "web-1", "message": "帮我把软件工程作业加入待办。"},
    )
    assert response.status_code == 200
    proposed = response.get_json()
    assert proposed["proposal"]["status"] == "proposed"
    proposal_id = proposed["proposal"]["proposal_id"]
    assert count_tasks(db_path) == 4

    response = client.post(
        "/api/confirm",
        json={"session_id": "web-1", "proposal_id": proposal_id},
    )
    assert response.status_code == 200
    confirmed = response.get_json()
    assert confirmed["proposal"]["status"] == "consumed"
    assert count_tasks(db_path) == 5


def test_typed_confirmation_writes(db_path, store, test_tmp):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
            assistant(calls=[call("create_task", NEW_TASK, "c2")]),
            assistant(content="已创建。"),
        ]
    )
    client, _ = make_client(llm, db_path, store, test_tmp)

    first = client.post(
        "/api/chat",
        json={"session_id": "web-typed", "message": "创建软件工程待办。"},
    )
    assert first.get_json()["proposal"]["status"] == "proposed"
    assert count_tasks(db_path) == 4

    second = client.post(
        "/api/chat",
        json={"session_id": "web-typed", "message": "确认创建"},
    )
    assert second.status_code == 200
    assert second.get_json()["proposal"]["status"] == "consumed"
    assert count_tasks(db_path) == 5


def test_chat_then_reject_does_not_write(db_path, store, test_tmp):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
            assistant(content="已拒绝，没有写库。"),
        ]
    )
    client, _ = make_client(llm, db_path, store, test_tmp)

    response = client.post(
        "/api/chat",
        json={"session_id": "web-2", "message": "创建软件工程待办。"},
    )
    proposal_id = response.get_json()["proposal"]["proposal_id"]
    assert count_tasks(db_path) == 4

    response = client.post(
        "/api/reject",
        json={"session_id": "web-2", "proposal_id": proposal_id},
    )
    assert response.status_code == 200
    assert response.get_json()["proposal"]["status"] == "rejected"
    assert count_tasks(db_path) == 4


def test_execute_retries_confirmed_proposal(db_path, store, test_tmp):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
            assistant(calls=[call("create_task", NEW_TASK, "c2")]),
            assistant(content="已创建。"),
        ]
    )
    client, _ = make_client(llm, db_path, store, test_tmp)

    response = client.post(
        "/api/chat",
        json={"session_id": "web-3", "message": "创建软件工程待办。"},
    )
    proposal_id = response.get_json()["proposal"]["proposal_id"]
    assert count_tasks(db_path) == 4
    store.confirm("web-3", proposal_id)

    response = client.post(
        "/api/execute",
        json={"session_id": "web-3", "proposal_id": proposal_id},
    )
    assert response.status_code == 200
    assert response.get_json()["proposal"]["status"] == "consumed"
    assert count_tasks(db_path) == 5


def test_chat_requires_fields(db_path, store, test_tmp):
    client, _ = make_client(ScriptedLLM([]), db_path, store, test_tmp)
    response = client.post("/api/chat", json={"session_id": "web-4"})
    assert response.status_code == 400


def test_confirm_unknown_proposal_is_400(db_path, store, test_tmp):
    client, _ = make_client(ScriptedLLM([]), db_path, store, test_tmp)
    response = client.post(
        "/api/confirm",
        json={"session_id": "web-5", "proposal_id": "P-NOTFOUND"},
    )
    assert response.status_code == 400


def test_chat_without_model_key_reports_configuration_error(db_path, store, test_tmp):
    app = create_app(
        llm=None,
        llm_error="未配置 DEEPSEEK_API_KEY",
        db_path=db_path,
        confirmations=store,
        sessions=SessionStore(),
        logger=JsonlLogger(test_tmp / "web.jsonl"),
        today_provider=lambda: TODAY,
    )
    app.config.update(TESTING=True)
    client = app.test_client()
    response = client.post(
        "/api/chat",
        json={"session_id": "web-6", "message": "你好"},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["error"] == "LLM_NOT_CONFIGURED"
    assert "模型未配置" in payload["reply"]


def test_health_endpoint(db_path, store, test_tmp):
    client, _ = make_client(ScriptedLLM([]), db_path, store, test_tmp)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.get_json()["llm_configured"] is True
