from __future__ import annotations

from tools.registry import ToolRegistry
from tools.assignments import GetAssignmentsTool
from tools.v2_tasks import (
    V2ArchiveTaskTool,
    V2CompleteTaskTool,
    V2CreateTaskTool,
    V2DeleteTaskTool,
    V2GetTaskDetailTool,
    V2GetTasksTool,
    V2ReopenTaskTool,
    V2RescheduleTaskTool,
    V2UpdateTaskTool,
)
from tools.v2_reminders import (
    V2CancelReminderTool,
    V2ListRemindersTool,
    V2SetReminderTool,
    V2SnoozeReminderTool,
)


def build_v2_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (
        GetAssignmentsTool(),
        V2GetTasksTool(),
        V2GetTaskDetailTool(),
        V2CreateTaskTool(),
        V2UpdateTaskTool(),
        V2RescheduleTaskTool(),
        V2CompleteTaskTool(),
        V2ReopenTaskTool(),
        V2ArchiveTaskTool(),
        V2DeleteTaskTool(),
        V2ListRemindersTool(),
        V2SetReminderTool(),
        V2SnoozeReminderTool(),
        V2CancelReminderTool(),
    ):
        registry.register(tool)
    return registry
