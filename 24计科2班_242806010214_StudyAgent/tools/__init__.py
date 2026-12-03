from .assignments import GetAssignmentsTool
from .base import AbstractTool, Tool
from .context import ToolContext
from .definitions import TOOL_DEFINITIONS
from .errors import ToolError
from .registry import ToolRegistry, build_default_registry
from .tasks import CreateTaskTool, GetTasksTool

__all__ = [
    "Tool",
    "AbstractTool",
    "ToolContext",
    "ToolRegistry",
    "build_default_registry",
    "GetAssignmentsTool",
    "GetTasksTool",
    "CreateTaskTool",
    "TOOL_DEFINITIONS",
    "ToolError",
    "get_assignments",
    "get_tasks",
    "create_task",
]

_default_registry = build_default_registry()


def get_assignments(ctx: ToolContext, *, course: str | None = None, due_before: str | None = None) -> dict:
    """Compatibility wrapper; new code should use ToolRegistry."""
    return _default_registry.dispatch("get_assignments", {"course": course, "due_before": due_before}, ctx)


def get_tasks(ctx: ToolContext, *, status: str | None = None, course: str | None = None) -> dict:
    return _default_registry.dispatch("get_tasks", {"status": status, "course": course}, ctx)


def create_task(
    ctx: ToolContext,
    *,
    title: str,
    course: str,
    due_at: str,
    priority: str,
) -> dict:
    return _default_registry.dispatch(
        "create_task",
        {"title": title, "course": course, "due_at": due_at, "priority": priority},
        ctx,
    )
