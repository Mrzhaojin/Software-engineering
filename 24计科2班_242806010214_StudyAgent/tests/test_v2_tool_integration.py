from __future__ import annotations

import pytest

from agent.loop import AgentLoop
from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from runtime.confirmations import ConfirmationStore
from tools.context import ToolContext
from tools.v2_registry import build_v2_registry


@pytest.fixture()
def tool_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-TOOL")
    return db_path


def test_v2_create_tool_requires_proposal_and_confirm_v2_writes(tool_db):
    conn = connect(tool_db)
    try:
        auth = AuthService(conn)
        alice = auth.register("INV-TOOL", "alice", "password123")
        conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-tool', ?, ?)", (alice.tenant_id, alice.user_id))
        ctx = TenantContext(alice.tenant_id, alice.user_id)
        registry = build_v2_registry()
        tool_ctx = ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id="s-tool", tenant_context=ctx)

        result = registry.dispatch("create_task", {
            "title": "编译原理作业", "course": "编译原理", "due_at": "2026-12-25",
        }, tool_ctx)
        assert result["ok"] is False
        assert result["error"]["code"] == "CONFIRMATION_REQUIRED"
        proposal = result["error"]["details"]["proposal"]
        assert proposal["status"] == "proposed"
        assert conn.execute("SELECT COUNT(*) FROM tasks WHERE tenant_id=?", (alice.tenant_id,)).fetchone()[0] == 0

        # confirm_v2 是 AgentLoop 的 v2 确认路径：确认 + 执行；提案未确认前不会写库
        executed = AgentLoop(None, ConfirmationStore()).confirm_v2(conn, ctx, "s-tool", proposal["proposal_id"])
        assert executed["task"].title == "编译原理作业"
        assert conn.execute("SELECT COUNT(*) FROM tasks WHERE tenant_id=?", (alice.tenant_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_v2_tools_use_tenant_context_and_confirm_execution(tool_db):
    conn = connect(tool_db)
    try:
        auth = AuthService(conn)
        alice = auth.register("INV-TOOL", "alice", "password123")
        conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-tool2', ?, ?)", (alice.tenant_id, alice.user_id))
        ctx = TenantContext(alice.tenant_id, alice.user_id)
        registry = build_v2_registry()
        tool_ctx = ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id="s-tool2", tenant_context=ctx)

        proposal_result = registry.dispatch("create_task", {"title": "操作系统实验", "course": "操作系统", "due_at": "2026-12-28"}, tool_ctx)
        pid = proposal_result["error"]["details"]["proposal"]["proposal_id"]
        from runtime.persistent_proposals import PersistentProposalStore
        PersistentProposalStore(conn, ctx).confirm("s-tool2", pid)
        approved_ctx = ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id="s-tool2", tenant_context=ctx, approved_proposal_id=pid)
        executed = registry.dispatch("create_task", {"title": "操作系统实验", "course": "操作系统", "due_at": "2026-12-28"}, approved_ctx)
        assert executed["ok"] is True
        task = executed["data"]["task"]

        listed = registry.dispatch("get_tasks", {}, tool_ctx)
        assert listed["data"]["count"] == 1
        detail = registry.dispatch("get_task_detail", {"task_id": task["task_id"]}, tool_ctx)
        assert detail["data"]["task"]["title"] == "操作系统实验"

        # 没有租户上下文时拒绝
        no_tenant = ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id="s-tool2")
        denied = registry.dispatch("get_tasks", {}, no_tenant)
        assert denied["error"]["code"] == "TENANT_REQUIRED"
    finally:
        conn.close()

def test_v2_reminder_tool_proposal_and_list(tool_db):
    from db.v2_repositories import TenantTaskRepository
    conn = connect(tool_db)
    try:
        auth = AuthService(conn)
        alice = auth.register("INV-TOOL", "alice", "password123")
        conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-rem', ?, ?)", (alice.tenant_id, alice.user_id))
        ctx = TenantContext(alice.tenant_id, alice.user_id)
        task = TenantTaskRepository(conn, ctx).create(title="操作系统实验", course="操作系统", due_at="2026-12-28")
        registry = build_v2_registry()
        tool_ctx = ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id="s-rem", tenant_context=ctx)
        result = registry.dispatch("set_reminder", {"task_id": task.task_id, "remind_at": "2026-12-27T09:00:00Z"}, tool_ctx)
        assert result["error"]["code"] == "CONFIRMATION_REQUIRED"
        proposal = result["error"]["details"]["proposal"]
        from services.reminder_commands import ReminderCommandService
        service = ReminderCommandService(conn, ctx)
        service.confirm("s-rem", proposal["proposal_id"])
        executed = service.execute(proposal["proposal_id"])
        assert executed["reminder"].task_id == task.task_id
        listed = registry.dispatch("list_reminders", {}, tool_ctx)
        assert listed["data"]["count"] == 1
    finally:
        conn.close()
