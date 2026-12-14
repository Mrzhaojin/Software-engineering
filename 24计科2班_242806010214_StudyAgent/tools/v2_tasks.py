from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from db.v2_repositories import TaskError
from runtime.persistent_proposals import ProposalError
from tools.base import AbstractTool
from tools.context import ToolContext
from tools.errors import ToolError, ok


def _serialize(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    return value


def _require_v2(ctx: ToolContext) -> None:
    if ctx.tenant_context is None or ctx.task_commands is None or ctx.v2_task_repo is None:
        raise ToolError("TENANT_REQUIRED", "该工具需要登录租户上下文")


def _map_error(exc: Exception) -> ToolError:
    if isinstance(exc, (ProposalError, TaskError)):
        return ToolError(exc.code, exc.message)
    return ToolError("TASK_OPERATION_FAILED", "任务操作失败")


class V2GetTasksTool(AbstractTool):
    name = "get_tasks"
    allowed_args = frozenset({"status", "course"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        _require_v2(ctx)
        status = args.get("status")
        course = args.get("course")
        items = ctx.v2_task_repo.list(status=status, course=course)
        return ok({"items": [_serialize(item) for item in items], "count": len(items)})


class V2GetTaskDetailTool(AbstractTool):
    name = "get_task_detail"
    allowed_args = frozenset({"task_id"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        _require_v2(ctx)
        try:
            task = ctx.v2_task_repo.get(int(args["task_id"]))
        except (TaskError, TypeError, ValueError) as exc:
            raise _map_error(exc) from None
        return ok({"task": _serialize(task)})


class _V2WriteTool(AbstractTool):
    operation = ""

    def payload(self, args: dict[str, Any]) -> dict[str, Any]:
        return dict(args)

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        _require_v2(ctx)
        payload = self.payload(args)
        try:
            if ctx.approved_proposal_id:
                result = ctx.task_commands.execute(ctx.approved_proposal_id, ctx.proposal_index)
                return ok(_serialize(result))
            proposal = ctx.task_commands.request(ctx.session_id, self.operation, payload)
        except (ProposalError, TaskError, TypeError, ValueError) as exc:
            raise _map_error(exc) from None
        raise ToolError(
            "CONFIRMATION_REQUIRED",
            "已生成待确认提案，尚未写库；请向用户展示变更并等待确认",
            details={"proposal": proposal},
        )


class V2CreateTaskTool(_V2WriteTool):
    name = "create_task"
    operation = "create"
    allowed_args = frozenset({"title", "course", "due_at", "priority", "notes", "tags"})

    def payload(self, args: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": args.get("title"),
            "course": args.get("course"),
            "due_at": args.get("due_at"),
            "priority": args.get("priority", "medium"),
            "notes": args.get("notes", ""),
            "tags": args.get("tags", ""),
        }


class V2UpdateTaskTool(_V2WriteTool):
    name = "update_task"
    operation = "update"
    allowed_args = frozenset({"task_id", "title", "course", "due_at", "priority", "notes", "tags"})

    def payload(self, args: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in args.items() if value is not None}


class V2RescheduleTaskTool(_V2WriteTool):
    name = "reschedule_task"
    operation = "reschedule"
    allowed_args = frozenset({"task_id", "new_due_at"})

    def payload(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"task_id": args["task_id"], "new_due_at": args["new_due_at"]}


class V2CompleteTaskTool(_V2WriteTool):
    name = "complete_task"
    operation = "complete"
    allowed_args = frozenset({"task_id"})


class V2ReopenTaskTool(_V2WriteTool):
    name = "reopen_task"
    operation = "reopen"
    allowed_args = frozenset({"task_id"})


class V2ArchiveTaskTool(_V2WriteTool):
    name = "archive_task"
    operation = "archive"
    allowed_args = frozenset({"task_id"})


class V2DeleteTaskTool(_V2WriteTool):
    name = "delete_task"
    operation = "delete"
    allowed_args = frozenset({"task_id"})

