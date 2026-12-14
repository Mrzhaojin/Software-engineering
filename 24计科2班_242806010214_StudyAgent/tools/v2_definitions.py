from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = PROJECT_ROOT / "docs" / "schemas"


def _load(filename: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))


def _tool(name: str, description: str, schema_file: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": _load(schema_file)},
    }


V2_TOOL_DEFINITIONS = [
    _tool("get_assignments", "查询课程作业（只读）；可按课程、截止日期过滤。", "get_assignments.input.schema.json"),
    _tool("get_tasks", "查询当前登录租户的任务；只读，可按状态/课程过滤。", "get_tasks.input.schema.json"),
    _tool("get_task_detail", "查看当前租户某个任务详情。", "get_task_detail.input.schema.json"),
    _tool("create_task", "创建任务：必须先返回待确认提案；确认后再次调用才写库。", "create_task_v2.input.schema.json"),
    _tool("update_task", "修改任务字段；走提案确认。", "update_task.input.schema.json"),
    _tool("reschedule_task", "延期任务；走提案确认。", "reschedule_task.input.schema.json"),
    _tool("complete_task", "完成待办；走提案确认。", "complete_task.input.schema.json"),
    _tool("reopen_task", "重开待办；走提案确认。", "reopen_task.input.schema.json"),
    _tool("archive_task", "归档待办；走提案确认。", "archive_task.input.schema.json"),
    _tool("delete_task", "删除待办；不可恢复，走提案确认。", "delete_task.input.schema.json"),
    _tool("set_reminder", "给任务设置站内提醒；走提案确认。", "set_reminder.input.schema.json"),
    _tool("list_reminders", "列出当前租户提醒，可按任务过滤；只读。", "list_reminders.input.schema.json"),
    _tool("snooze_reminder", "稍后提醒；走提案确认。", "snooze_reminder.input.schema.json"),
    _tool("cancel_reminder", "取消提醒；走提案确认。", "cancel_reminder.input.schema.json"),
]
