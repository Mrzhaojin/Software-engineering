from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from runtime.confirmations import ConfirmationStore
from tools import TOOL_DEFINITIONS, create_task, get_assignments, get_tasks
from tools.context import ToolContext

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


def _count_tasks(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


def _propose_and_confirm(store: ConfirmationStore, payload: dict, session_id: str = "test-session"):
    proposal = store.propose(session_id, [payload])
    store.confirm(session_id, proposal.proposal_id)
    return proposal


class Clock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: int) -> None:
        self.current += timedelta(seconds=seconds)


class BrokenConn:
    def execute(self, *args, **kwargs):
        raise sqlite3.OperationalError("timeout")


def test_get_assignments_by_course(ctx):
    result = get_assignments(ctx, course="数据结构")
    assert result["ok"] is True
    assert result["data"]["count"] == 1
    assert result["data"]["items"][0]["title"] == "链表实验报告"


def test_get_assignments_due_before(ctx):
    result = get_assignments(ctx, due_before="2026-11-15")
    assert result["ok"] is True
    assert result["data"]["count"] == 3
    assert [item["due_at"] for item in result["data"]["items"]] == [
        "2026-11-09",
        "2026-11-11",
        "2026-11-13",
    ]


def test_get_assignments_unknown_course_is_success(ctx):
    result = get_assignments(ctx, course="量子编程")
    assert result["ok"] is True
    assert result["data"]["count"] == 0


def test_get_assignments_invalid_date(ctx):
    result = get_assignments(ctx, due_before="2026-02-30")
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_ARGUMENT"
    assert result["error"]["field"] == "due_before"


def test_get_assignments_timeout_is_reported(store):
    broken = ToolContext(conn=BrokenConn(), confirmations=store, session_id="s")
    result = get_assignments(broken)
    assert result["ok"] is False
    assert result["error"]["code"] == "TIMEOUT"
    assert result["error"]["retryable"] is True


def test_get_tasks_done(ctx):
    result = get_tasks(ctx, status="done")
    assert result["ok"] is True
    assert result["data"]["count"] == 1
    assert result["data"]["items"][0]["task_id"] == 3


def test_get_tasks_invalid_status(ctx):
    result = get_tasks(ctx, status="deleted")
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_ARGUMENT"


def test_create_without_confirmation_is_rejected(ctx):
    result = create_task(ctx, **NEW_TASK)
    assert result["ok"] is False
    assert result["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert _count_tasks(ctx.conn) == 4


def test_create_with_proposed_but_unconfirmed_is_rejected(ctx, store):
    store.propose(ctx.session_id, [NEW_TASK])
    result = create_task(ctx, **NEW_TASK)
    assert result["ok"] is False
    assert result["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert _count_tasks(ctx.conn) == 4


def test_create_after_confirmation(ctx, store):
    proposal = _propose_and_confirm(store, NEW_TASK)
    result = create_task(ctx, **NEW_TASK)
    assert result["ok"] is True
    assert result["data"]["duplicate"] is False
    assert result["data"]["task_id"] == 5
    assert result["data"]["task"]["status"] == "todo"
    assert _count_tasks(ctx.conn) == 5
    view = store.get(proposal.proposal_id)
    assert view["status"] == "consumed"
    assert view["items"][0]["consumed"] is True


def test_create_duplicate_returns_existing_id(ctx, store):
    _propose_and_confirm(store, TASK_ONE)
    result = create_task(ctx, **TASK_ONE)
    assert result["ok"] is True
    assert result["data"]["duplicate"] is True
    assert result["data"]["task_id"] == 1
    assert _count_tasks(ctx.conn) == 4


def test_create_duplicate_without_confirmation_returns_existing(ctx):
    result = create_task(ctx, **TASK_ONE)
    assert result["ok"] is True
    assert result["data"]["duplicate"] is True
    assert result["data"]["task_id"] == 1
    assert _count_tasks(ctx.conn) == 4


def test_create_after_rejection_is_rejected(ctx, store):
    proposal = store.propose(ctx.session_id, [NEW_TASK])
    store.reject(ctx.session_id, proposal.proposal_id)
    result = create_task(ctx, **NEW_TASK)
    assert result["ok"] is False
    assert result["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert _count_tasks(ctx.conn) == 4


def test_create_payload_mismatch_is_rejected(ctx, store):
    _propose_and_confirm(store, NEW_TASK)
    changed = dict(NEW_TASK, title="另一个任务")
    result = create_task(ctx, **changed)
    assert result["ok"] is False
    assert result["error"]["code"] == "CONFIRMATION_MISMATCH"
    assert _count_tasks(ctx.conn) == 4


def test_create_after_expiry_is_rejected(conn):
    clock = Clock()
    store = ConfirmationStore(ttl_seconds=600, now_fn=clock)
    ctx = ToolContext(conn=conn, confirmations=store, session_id="expiry")
    _propose_and_confirm(store, NEW_TASK, session_id="expiry")
    clock.advance(601)
    result = create_task(ctx, **NEW_TASK)
    assert result["ok"] is False
    assert result["error"]["code"] == "CONFIRMATION_EXPIRED"
    assert _count_tasks(conn) == 4


def test_create_invalid_date_is_rejected_before_confirmation(ctx):
    result = create_task(
        ctx,
        title="坏日期",
        course="软件工程",
        due_at="2026-02-30",
        priority="high",
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_ARGUMENT"
    assert _count_tasks(ctx.conn) == 4


def test_proposal_public_view_exposes_id(store):
    proposal = store.propose("ui-session", [NEW_TASK])
    view = store.get(proposal.proposal_id)
    assert view["proposal_id"] == proposal.proposal_id
    assert view["proposal_id"].startswith("P-")
    assert view["status"] == "proposed"
    assert view["items"][0]["payload"]["title"] == NEW_TASK["title"]


def test_tool_definitions_cover_three_tools_without_confirmed():
    names = [tool["function"]["name"] for tool in TOOL_DEFINITIONS]
    assert names == ["get_assignments", "get_tasks", "create_task"]
    create_schema = TOOL_DEFINITIONS[2]["function"]["parameters"]
    assert create_schema["additionalProperties"] is False
    assert "confirmed" not in create_schema["properties"]
