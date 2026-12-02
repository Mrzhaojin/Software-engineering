from __future__ import annotations

import copy
import json
from datetime import date

from agent.llm import AssistantMessage, LLMError, ToolCall
from agent.logger import JsonlLogger
from agent.loop import AgentLoop
from agent.session import SessionStore
from runtime.confirmations import ConfirmationStore

TODAY = date(2026, 11, 6)

NEW_TASK = {
    "title": "完成软件工程用例作业",
    "course": "软件工程",
    "due_at": "2026-11-13",
    "priority": "high",
}

TASK_ONE = {
    "title": "复习链表基本操作",
    "course": "数据结构",
    "due_at": "2026-11-08",
    "priority": "high",
}


class ScriptedLLM:
    model = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def chat(self, messages, tools):
        self.requests.append(copy.deepcopy(messages))
        if not self.responses:
            raise AssertionError("no scripted response left")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def call(name: str, arguments: dict, call_id: str) -> ToolCall:
    return ToolCall(
        id=call_id,
        name=name,
        arguments=json.dumps(arguments, ensure_ascii=False),
    )


def assistant(content: str | None = None, calls: list[ToolCall] | None = None) -> AssistantMessage:
    return AssistantMessage(content=content, tool_calls=calls or [])


def make_loop(llm, store: ConfirmationStore, logger=None, max_steps: int = 6) -> AgentLoop:
    return AgentLoop(
        llm,
        store,
        SessionStore(),
        logger,
        max_steps=max_steps,
    )


def _count_tasks(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


def test_multi_step_tool_loop(conn, store):
    llm = ScriptedLLM(
        [
            assistant(
                calls=[
                    call("get_assignments", {"due_before": "2026-11-15"}, "c1"),
                    call("get_tasks", {}, "c2"),
                ]
            ),
            assistant(content="下周有 3 项作业，最早的是数据结构链表实验报告。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "我下周有哪些作业？", conn, today=TODAY)

    assert result.error is None
    assert len(result.tool_calls) == 2
    assert result.proposal is None
    assert "3 项" in result.reply
    assert len(llm.requests) == 2
    roles = [message["role"] for message in llm.requests[1]]
    assert "tool" in roles


def test_create_task_first_registers_proposal(conn, store):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="已登记为待确认提案，请在界面确认。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "帮我把软件工程作业加入待办。", conn, today=TODAY)

    assert result.error is None
    assert result.proposal is not None
    assert result.proposal["status"] == "proposed"
    assert result.proposal["proposal_id"].startswith("P-")
    assert result.proposal["items"][0]["payload"]["title"] == NEW_TASK["title"]
    assert _count_tasks(conn) == 4
    assert result.tool_calls[0].error_code == "CONFIRMATION_REQUIRED"
    assert (
        result.tool_calls[0].result["error"]["details"]["proposal"]["proposal_id"]
        == result.proposal["proposal_id"]
    )


def test_confirm_event_writes_task(conn, store):
    first = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
        ]
    )
    loop = make_loop(first, store)
    first_result = loop.run_turn("s1", "帮我创建软件工程待办。", conn, today=TODAY)
    proposal_id = first_result.proposal["proposal_id"]
    store.confirm("s1", proposal_id)

    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c2")]),
            assistant(content="已创建，task_id=5。"),
        ]
    )
    loop.llm = llm
    result = loop.run_turn(
        "s1",
        "我已确认，请创建。",
        conn,
        today=TODAY,
        event={"type": "confirm", "proposal_id": proposal_id},
    )

    assert result.error is None
    assert _count_tasks(conn) == 5
    assert result.tool_calls[0].ok is True
    assert result.proposal["status"] == "consumed"
    assert any(
        proposal_id in (message.get("content") or "")
        for message in llm.requests[0]
        if message.get("role") == "system"
    )


def test_reject_event_does_not_write(conn, store):
    first = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
        ]
    )
    loop = make_loop(first, store)
    first_result = loop.run_turn("s1", "帮我创建软件工程待办。", conn, today=TODAY)
    proposal_id = first_result.proposal["proposal_id"]
    store.reject("s1", proposal_id)

    llm = ScriptedLLM([assistant(content="已拒绝，没有写库。")])
    loop.llm = llm
    result = loop.run_turn(
        "s1",
        "我拒绝这个提案。",
        conn,
        today=TODAY,
        event={"type": "reject", "proposal_id": proposal_id},
    )

    assert result.error is None
    assert _count_tasks(conn) == 4
    assert result.proposal["status"] == "rejected"


def test_mismatched_payload_after_confirm_is_blocked(conn, store):
    first = ScriptedLLM(
        [
            assistant(calls=[call("create_task", NEW_TASK, "c1")]),
            assistant(content="请确认。"),
        ]
    )
    loop = make_loop(first, store)
    first_result = loop.run_turn("s1", "帮我创建软件工程待办。", conn, today=TODAY)
    proposal_id = first_result.proposal["proposal_id"]
    store.confirm("s1", proposal_id)

    changed = dict(NEW_TASK, title="另一个任务")
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", changed, "c2")]),
            assistant(content="内容与已确认提案不一致，未创建。"),
        ]
    )
    loop.llm = llm
    result = loop.run_turn(
        "s1",
        "创建。",
        conn,
        today=TODAY,
        event={"type": "confirm", "proposal_id": proposal_id},
    )

    assert _count_tasks(conn) == 4
    assert result.tool_calls[0].error_code == "CONFIRMATION_MISMATCH"


def test_invalid_tool_arguments_do_not_create_proposal(conn, store):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", {"title": "缺日期", "course": "软件工程"}, "c1")]),
            assistant(content="缺少截止日期，无法创建。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "创建一个待办。", conn, today=TODAY)

    assert _count_tasks(conn) == 4
    assert result.proposal is None
    assert result.tool_calls[0].error_code == "INVALID_ARGUMENT"


def test_unknown_tool_is_rejected(conn, store):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("delete_all_tasks", {}, "c1")]),
            assistant(content="没有删除工具，无法执行。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "删除所有任务。", conn, today=TODAY)

    assert result.error is None
    assert result.tool_calls[0].error_code == "INVALID_ARGUMENT"
    assert _count_tasks(conn) == 4


def test_multiple_create_calls_form_one_proposal(conn, store):
    second_task = dict(NEW_TASK, title="整理数据库笔记", course="数据库原理", due_at="2026-11-11")
    llm = ScriptedLLM(
        [
            assistant(
                calls=[
                    call("create_task", NEW_TASK, "c1"),
                    call("create_task", second_task, "c2"),
                ]
            ),
            assistant(content="已登记两条待办，请确认。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "把这两项加入待办。", conn, today=TODAY)

    assert result.proposal is not None
    assert len(result.proposal["items"]) == 2
    assert _count_tasks(conn) == 4


def test_duplicate_is_reported_without_proposal(conn, store):
    llm = ScriptedLLM(
        [
            assistant(calls=[call("create_task", TASK_ONE, "c1")]),
            assistant(content="该待办已存在。"),
        ]
    )
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "创建复习链表待办。", conn, today=TODAY)

    assert result.proposal is None
    assert result.tool_calls[0].ok is True
    assert result.tool_calls[0].result["data"]["duplicate"] is True
    assert _count_tasks(conn) == 4


def test_max_steps_stops_loop(conn, store):
    llm = ScriptedLLM([assistant(calls=[call("get_tasks", {}, f"c{i}")]) for i in range(3)])
    loop = make_loop(llm, store, max_steps=2)
    result = loop.run_turn("s1", "查一下待办。", conn, today=TODAY)

    assert result.error == "MAX_STEPS"
    assert len(result.tool_calls) == 2


def test_history_is_kept_across_turns(conn, store):
    first = ScriptedLLM([assistant(content="好的，按每天 2 小时安排。")])
    loop = make_loop(first, store)
    loop.run_turn("s1", "我每天能学 2 小时。", conn, today=TODAY)

    second = ScriptedLLM([assistant(content="已按每天 1 小时重算。")])
    loop.llm = second
    loop.run_turn("s1", "改成每天 1 小时。", conn, today=TODAY)

    joined = json.dumps(second.requests[0], ensure_ascii=False)
    assert "每天能学 2 小时" in joined


def test_llm_error_is_reported_without_writes(conn, store):
    llm = ScriptedLLM([LLMError("timeout")])
    loop = make_loop(llm, store)
    result = loop.run_turn("s1", "查作业。", conn, today=TODAY)

    assert result.error == "LLM_ERROR"
    assert "模型调用失败" in result.reply
    assert _count_tasks(conn) == 4


def test_jsonl_logging_contains_tool_calls(conn, store, test_tmp):
    log_path = test_tmp / "agent.jsonl"
    llm = ScriptedLLM(
        [
            assistant(calls=[call("get_tasks", {}, "c1")]),
            assistant(content="你有 4 条待办。"),
        ]
    )
    loop = make_loop(llm, store, logger=JsonlLogger(log_path))
    loop.run_turn("s1", "查看待办。", conn, today=TODAY)

    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    events = [line["event"] for line in lines]
    assert "llm_request" in events
    assert "llm_response" in events
    assert "tool_call" in events
    assert "turn_end" in events
    tool_event = next(line for line in lines if line["event"] == "tool_call")
    assert tool_event["name"] == "get_tasks"
