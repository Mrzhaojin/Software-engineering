from __future__ import annotations

import pytest

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from runtime.confirmations import ConfirmationStore
from runtime.persistent_proposals import PersistentProposalStore
from tools.context import ToolContext
from tools.v2_registry import build_v2_registry


@pytest.fixture()
def matrix_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-MATRIX")
    return db_path


def _ctx(conn, ctx, session_id, approved=None):
    return ToolContext(conn=conn, confirmations=ConfirmationStore(), session_id=session_id, tenant_context=ctx, approved_proposal_id=approved)


def _write(conn, registry, ctx, tenant, session_id, name, args):
    first = registry.dispatch(name, args, _ctx(conn, tenant, session_id))
    assert first["ok"] is False, (name, first)
    assert first["error"]["code"] == "CONFIRMATION_REQUIRED", (name, first)
    proposal = first["error"]["details"]["proposal"]
    PersistentProposalStore(conn, tenant).confirm(session_id, proposal["proposal_id"])
    done = registry.dispatch(name, args, _ctx(conn, tenant, session_id, proposal["proposal_id"]))
    assert done["ok"] is True, (name, done)
    return done["data"]


def test_every_v2_tool_is_wired_and_writes_after_confirmation(matrix_db):
    conn = connect(matrix_db)
    try:
        auth = AuthService(conn)
        user = auth.register("INV-MATRIX", "matrix_user", "password123")
        tenant = TenantContext(user.tenant_id, user.user_id)
        conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-matrix', ?, ?)", (tenant.tenant_id, tenant.user_id))
        registry = build_v2_registry()
        reader = _ctx(conn, tenant, "s-matrix")

        # 读工具
        assert "get_assignments" in registry.names()
        assignments = registry.dispatch("get_assignments", {}, reader)
        assert assignments["ok"] is True
        assert registry.dispatch("get_tasks", {}, reader)["data"]["count"] == 0

        # 创建
        created = _write(conn, registry, None, tenant, "s-matrix", "create_task", {
            "title": "工具矩阵任务", "course": "软件工程", "due_at": "2026-12-20", "priority": "medium",
        })
        task_id = created["task"]["task_id"]
        assert created["task"]["status"] == "todo"

        # 详情 + 修改
        detail = registry.dispatch("get_task_detail", {"task_id": task_id}, reader)
        assert detail["data"]["task"]["title"] == "工具矩阵任务"
        updated = _write(conn, registry, None, tenant, "s-matrix", "update_task", {"task_id": task_id, "title": "修改后的任务", "priority": "high"})
        assert updated["task"]["title"] == "修改后的任务" and updated["task"]["priority"] == "high"

        # 延期
        moved = _write(conn, registry, None, tenant, "s-matrix", "reschedule_task", {"task_id": task_id, "new_due_at": "2026-12-28"})
        assert moved["task"]["due_at"] == "2026-12-28"

        # 完成 / 重开 / 归档
        assert _write(conn, registry, None, tenant, "s-matrix", "complete_task", {"task_id": task_id})["task"]["status"] == "done"
        assert _write(conn, registry, None, tenant, "s-matrix", "reopen_task", {"task_id": task_id})["task"]["status"] == "todo"
        archived = _write(conn, registry, None, tenant, "s-matrix", "archive_task", {"task_id": task_id})
        assert archived["task"]["archived_at"]
        assert registry.dispatch("get_tasks", {}, reader)["data"]["count"] == 0

        # 提醒：设置 / 列表 / 延后 / 取消
        reminder = _write(conn, registry, None, tenant, "s-matrix", "set_reminder", {"task_id": task_id, "remind_at": "2026-12-27T09:00:00Z"})["reminder"]
        rid = reminder["reminder_id"]
        listed = registry.dispatch("list_reminders", {"task_id": task_id}, reader)
        assert listed["data"]["count"] == 1
        assert _write(conn, registry, None, tenant, "s-matrix", "snooze_reminder", {"reminder_id": rid, "minutes": 30})["reminder"]["status"] == "snoozed"
        assert _write(conn, registry, None, tenant, "s-matrix", "cancel_reminder", {"reminder_id": rid})["reminder"]["status"] == "cancelled"

        # 删除
        deleted = _write(conn, registry, None, tenant, "s-matrix", "delete_task", {"task_id": task_id})
        assert deleted["deleted"] is True
        missing = registry.dispatch("get_task_detail", {"task_id": task_id}, reader)
        assert missing["ok"] is False and missing["error"]["code"] == "TASK_NOT_FOUND"
    finally:
        conn.close()
