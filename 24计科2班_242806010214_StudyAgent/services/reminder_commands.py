from __future__ import annotations

import sqlite3
from typing import Any

from auth.context import TenantContext
from runtime.persistent_proposals import PersistentProposalStore, ProposalError
from services.reminder_service import ReminderError, ReminderService


class ReminderCommandService:
    """提醒写操作：set/snooze/cancel 全部先落提案，确认后执行并 consume。"""

    OPERATIONS = {"set_reminder", "snooze_reminder", "cancel_reminder"}

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._service = ReminderService(conn, context)
        self._proposals = PersistentProposalStore(conn, context)

    def request(self, session_id: str, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        if operation not in self.OPERATIONS:
            raise ProposalError("INVALID_OPERATION", f"不支持的提醒操作：{operation}")
        target = payload.get("task_id") if operation == "set_reminder" else payload.get("reminder_id")
        try:
            target_id = int(target) if target is not None else None
        except (TypeError, ValueError):
            raise ProposalError("INVALID_PROPOSAL", "目标 ID 必须是整数") from None
        return self._proposals.request(session_id=session_id, operation=operation, payload=dict(payload), target_id=target_id)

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
        try:
            if operation == "set_reminder":
                item = self._service.create_for_task(int(payload["task_id"]), str(payload.get("remind_at") or ""))
                result: dict[str, Any] = {"operation": operation, "reminder": item}
            elif operation == "snooze_reminder":
                item = self._service.snooze(int(payload["reminder_id"]), int(payload.get("minutes") or 10))
                result = {"operation": operation, "reminder": item}
            elif operation == "cancel_reminder":
                item = self._service.cancel(int(payload["reminder_id"]))
                result = {"operation": operation, "reminder": item}
            else:
                raise ProposalError("INVALID_OPERATION", f"不支持的提醒操作：{operation}")
        except (ReminderError, KeyError, TypeError, ValueError) as exc:
            raise ProposalError("REMINDER_OPERATION_FAILED", str(exc)) from None
        self._proposals.consume(proposal_id, index)
        return result
