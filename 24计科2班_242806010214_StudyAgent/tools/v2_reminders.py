from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from runtime.persistent_proposals import ProposalError
from services.reminder_service import ReminderError
from tools.base import AbstractTool
from tools.context import ToolContext
from tools.errors import ToolError, ok


def _ser(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _ser(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_ser(item) for item in value]
    return value


def _require(ctx: ToolContext) -> None:
    if ctx.reminder_service is None or ctx.reminder_commands is None:
        raise ToolError("TENANT_REQUIRED", "该工具需要登录租户上下文")


def _error(exc: Exception) -> ToolError:
    if isinstance(exc, (ProposalError, ReminderError)):
        return ToolError(exc.code, exc.message)
    return ToolError("REMINDER_OPERATION_FAILED", "提醒操作失败")


class V2ListRemindersTool(AbstractTool):
    name = "list_reminders"
    allowed_args = frozenset({"task_id"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        _require(ctx)
        items = ctx.reminder_service.list(args.get("task_id"))
        return ok({"items": [_ser(item) for item in items], "count": len(items)})


class _ReminderWrite(AbstractTool):
    operation = ""

    def payload(self, args: dict[str, Any]) -> dict[str, Any]:
        return dict(args)

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        _require(ctx)
        payload = self.payload(args)
        try:
            if ctx.approved_proposal_id:
                return ok(_ser(ctx.reminder_commands.execute(ctx.approved_proposal_id, ctx.proposal_index)))
            proposal = ctx.reminder_commands.request(ctx.session_id, self.operation, payload)
        except (ProposalError, ReminderError, KeyError, TypeError, ValueError) as exc:
            raise _error(exc) from None
        raise ToolError("CONFIRMATION_REQUIRED", "提醒操作待确认", details={"proposal": proposal})


class V2SetReminderTool(_ReminderWrite):
    name = "set_reminder"
    operation = "set_reminder"
    allowed_args = frozenset({"task_id", "remind_at"})


class V2SnoozeReminderTool(_ReminderWrite):
    name = "snooze_reminder"
    operation = "snooze_reminder"
    allowed_args = frozenset({"reminder_id", "minutes"})


class V2CancelReminderTool(_ReminderWrite):
    name = "cancel_reminder"
    operation = "cancel_reminder"
    allowed_args = frozenset({"reminder_id"})
