from __future__ import annotations

from typing import Any

from .assignments import GetAssignmentsTool
from .base import Tool
from .context import ToolContext
from .errors import error_envelope
from .tasks import CreateTaskTool, GetTasksTool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not tool.name:
            raise ValueError("tool must have a name")
        self._tools[tool.name] = tool

    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def dispatch(self, name: str, args: dict[str, Any], ctx: ToolContext) -> dict:
        tool = self._tools.get(name)
        if tool is None:
            return error_envelope("INVALID_ARGUMENT", f"未知工具：{name}")
        return tool.execute(ctx, args)


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (GetAssignmentsTool(), GetTasksTool(), CreateTaskTool()):
        registry.register(tool)
    return registry
