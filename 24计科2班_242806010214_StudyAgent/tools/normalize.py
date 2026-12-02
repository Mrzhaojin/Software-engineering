from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

from .errors import ToolError

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PRIORITIES = frozenset({"high", "medium", "low"})
TASK_STATUSES = frozenset({"todo", "doing", "done"})


def normalize_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ToolError("INVALID_ARGUMENT", f"{field} 必须是字符串", field=field)
    text = unicodedata.normalize("NFKC", value)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ToolError("INVALID_ARGUMENT", f"{field} 不能为空", field=field)
    if len(text) > max_length:
        raise ToolError(
            "INVALID_ARGUMENT",
            f"{field} 不能超过 {max_length} 个字符",
            field=field,
        )
    return text


def parse_date(value: Any, field: str) -> date:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise ToolError(
            "INVALID_ARGUMENT",
            f"{field} 必须是 YYYY-MM-DD 格式的日期",
            field=field,
        )
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ToolError(
            "INVALID_ARGUMENT",
            f"{field} 不是真实存在的日期",
            field=field,
        ) from exc
    if parsed.isoformat() != value:
        raise ToolError(
            "INVALID_ARGUMENT",
            f"{field} 不是真实存在的日期",
            field=field,
        )
    return parsed


def normalize_priority(value: Any) -> str:
    if not isinstance(value, str):
        raise ToolError("INVALID_ARGUMENT", "priority 必须是字符串", field="priority")
    priority = value.strip().lower()
    if priority not in PRIORITIES:
        raise ToolError(
            "INVALID_ARGUMENT",
            "priority 只能是 high、medium 或 low",
            field="priority",
        )
    return priority


def normalize_status(value: Any) -> str:
    if not isinstance(value, str):
        raise ToolError("INVALID_ARGUMENT", "status 必须是字符串", field="status")
    status = value.strip().lower()
    if status not in TASK_STATUSES:
        raise ToolError(
            "INVALID_ARGUMENT",
            "status 只能是 todo、doing 或 done",
            field="status",
        )
    return status


def normalize_payload(item: dict[str, Any]) -> dict[str, str]:
    if not isinstance(item, dict):
        raise ToolError("INVALID_ARGUMENT", "待办条目必须是对象")
    return {
        "title": normalize_text(item.get("title"), "title", 100),
        "course": normalize_text(item.get("course"), "course", 60),
        "due_at": parse_date(item.get("due_at"), "due_at").isoformat(),
        "priority": normalize_priority(item.get("priority")),
    }


def dedupe_key(payload: dict[str, str]) -> tuple[str, str, str]:
    return (
        payload["title"].casefold(),
        payload["course"].casefold(),
        payload["due_at"],
    )
