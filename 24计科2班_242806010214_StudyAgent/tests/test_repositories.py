from __future__ import annotations

from agent.proposal_coordinator import ProposalCoordinator
from db.repositories import SqliteAssignmentRepository, SqliteTaskRepository
from tools import ToolRegistry, build_default_registry
from tools.context import ToolContext

NEW_TASK = {
    "title": "完成软件工程用例作业",
    "course": "软件工程",
    "due_at": "2026-11-13",
    "priority": "high",
}


def test_assignment_repository_course(conn):
    repo = SqliteAssignmentRepository(conn)
    items = repo.find(course="数据结构")
    assert len(items) == 1
    assert items[0].title == "链表实验报告"


def test_assignment_repository_due_before(conn):
    repo = SqliteAssignmentRepository(conn)
    items = repo.find(due_before="2026-11-15")
    assert [item.due_at for item in items] == ["2026-11-09", "2026-11-11", "2026-11-13"]


def test_task_repository_list_and_duplicate(conn):
    repo = SqliteTaskRepository(conn)
    assert len(repo.list(status="done")) == 1
    duplicate = repo.find_duplicate("复习链表基本操作", "数据结构", "2026-11-08")
    assert duplicate is not None and duplicate.task_id == 1
    assert repo.find_duplicate("不存在", "数据结构", "2026-11-08") is None


def test_task_repository_insert(conn):
    repo = SqliteTaskRepository(conn)
    task = repo.insert(NEW_TASK["title"], NEW_TASK["course"], NEW_TASK["due_at"], NEW_TASK["priority"])
    assert task.task_id == 5
    assert task.status == "todo"
    assert repo.get(5).title == NEW_TASK["title"]


def test_registry_names_and_unknown_tool(conn, store):
    registry = build_default_registry()
    assert registry.names() == ["create_task", "get_assignments", "get_tasks"]
    ctx = ToolContext(conn=conn, confirmations=store, session_id="s")
    result = registry.dispatch("delete_all_tasks", {}, ctx)
    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_ARGUMENT"


def test_registry_dispatch_query(conn, store):
    registry = build_default_registry()
    ctx = ToolContext(conn=conn, confirmations=store, session_id="s")
    result = registry.dispatch("get_assignments", {"course": "数据结构"}, ctx)
    assert result["ok"] is True
    assert result["data"]["count"] == 1


def test_proposal_coordinator_roundtrip(store):
    coordinator = ProposalCoordinator(store)
    proposal = coordinator.propose("s", NEW_TASK)
    assert proposal.status == "proposed"
    store.confirm("s", proposal.proposal_id)
    assert coordinator.get(proposal.proposal_id)["status"] == "confirmed"
    coordinator.consume(proposal.proposal_id, 0)
    assert coordinator.get(proposal.proposal_id)["status"] == "consumed"


def test_registry_custom_tool_registration(conn, store):
    class FakeTool:
        name = "fake"

        def execute(self, ctx, args):
            return {"ok": True, "data": {"echo": args.get("value")}}

    registry = ToolRegistry()
    registry.register(FakeTool())
    ctx = ToolContext(conn=conn, confirmations=store, session_id="s")
    result = registry.dispatch("fake", {"value": 7}, ctx)
    assert result["data"]["echo"] == 7
