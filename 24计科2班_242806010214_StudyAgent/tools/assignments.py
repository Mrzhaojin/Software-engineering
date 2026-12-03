from __future__ import annotations

from typing import Any

from .base import AbstractTool
from .context import ToolContext
from .errors import ok
from .normalize import normalize_text, parse_date


class GetAssignmentsTool(AbstractTool):
    name = "get_assignments"
    allowed_args = frozenset({"course", "due_before"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        course = (
            normalize_text(args.get("course"), "course", 60)
            if args.get("course") is not None
            else None
        )
        due_before = (
            parse_date(args.get("due_before"), "due_before").isoformat()
            if args.get("due_before") is not None
            else None
        )
        items = [item.to_dict() for item in ctx.assignment_repo.find(course, due_before)]
        return ok({"items": items, "count": len(items)})
