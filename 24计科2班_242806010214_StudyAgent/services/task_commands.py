from __future__ import annotations

import sqlite3
from typing import Any

from auth.context import TenantContext
from db.v2_repositories import TaskError, TenantTaskRepository
from runtime.persistent_proposals import PersistentProposalStore, ProposalError


class TaskCommandService:
    """任务写操作的提案式应用服务：request → confirm → execute → consume。"""

    OPERATIONS = {"create", "update", "reschedule", "complete", "reopen", "archive", "delete"}

    def __init__(
        self,
        conn: sqlite3.Connection,
        context: TenantContext,
        *,
        proposals: PersistentProposalStore | None = None,
    ) -> None:
        self._conn = conn
        self._ctx = context
        self._repo = TenantTaskRepository(conn, context)
        self._proposals = proposals or PersistentProposalStore(conn, context)

    def request(self, session_id: str, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        if operation not in self.OPERATIONS:
            raise ProposalError("INVALID_OPERATION", f"不支持的任务操作：{operation}")
        if not isinstance(payload, dict):
            raise ProposalError("INVALID_PROPOSAL", "任务参数必须是对象")
        if operation != "create" and not payload.get("task_id"):
            raise ProposalError("INVALID_PROPOSAL", "缺少 task_id")
        target_id = int(payload["task_id"]) if payload.get("task_id") else None
        return self._proposals.request(
            session_id=session_id,
            operation=operation,
            payload=dict(payload),
            target_id=target_id,
        )

    def confirm(self, session_id: str, proposal_id: str) -> dict[str, Any]:
        return self._proposals.confirm(session_id, proposal_id)

    def reject(self, session_id: str, proposal_id: str) -> dict[str, Any]:
        return self._proposals.reject(session_id, proposal_id)

    def execute(self, proposal_id: str, item_index: int = 0) -> dict[str, Any]:
        payload, index = self._proposals.load_confirmed_item(proposal_id, item_index)
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise ProposalError("PROPOSAL_NOT_FOUND", "提案不存在")
        operation = proposal["operation"]
        task_id = payload.pop("task_id", None)
        try:
            if operation == "create":
                task = self._repo.create(
                    title=payload.get("title", ""),
                    course=payload.get("course", ""),
                    due_at=payload.get("due_at", ""),
                    priority=payload.get("priority", "medium"),
                    notes=payload.get("notes", ""),
                    tags=payload.get("tags", ""),
                )
                result: dict[str, Any] = {"operation": operation, "task": task}
            elif operation == "update":
                if task_id is None:
                    raise ProposalError("INVALID_PROPOSAL", "缺少 task_id")
                task = self._repo.update(int(task_id), **{k: v for k, v in payload.items() if k != "task_id"})
                result = {"operation": operation, "task": task}
            elif operation == "reschedule":
                task = self._repo.reschedule(int(task_id), str(payload.get("new_due_at") or payload.get("due_at") or ""))
                result = {"operation": operation, "task": task}
            elif operation == "complete":
                result = {"operation": operation, "task": self._repo.complete(int(task_id))}
            elif operation == "reopen":
                result = {"operation": operation, "task": self._repo.reopen(int(task_id))}
            elif operation == "archive":
                result = {"operation": operation, "task": self._repo.archive(int(task_id))}
            elif operation == "delete":
                self._repo.delete(int(task_id))
                result = {"operation": operation, "deleted": True, "task_id": int(task_id)}
            else:
                raise ProposalError("INVALID_OPERATION", f"不支持的任务操作：{operation}")
        except TaskError:
            raise
        self._proposals.consume(proposal_id, index)
        return result
