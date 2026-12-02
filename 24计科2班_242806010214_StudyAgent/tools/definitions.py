from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = PROJECT_ROOT / "docs" / "schemas"


def _load_schema(filename: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))


def _tool(name: str, description: str, schema_file: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": _load_schema(schema_file),
        },
    }


TOOL_DEFINITIONS = [
    _tool(
        "get_assignments",
        "查询课程作业（只读）。可按课程、截止日期过滤；返回真实 SQLite 数据，不编造。",
        "get_assignments.input.schema.json",
    ),
    _tool(
        "get_tasks",
        "查询用户已有待办（只读）。可按状态、课程过滤。",
        "get_tasks.input.schema.json",
    ),
    _tool(
        "create_task",
        "在用户明确确认后创建一条待办（写入 SQLite）。必须先由运行时生成并确认提案；本工具不接受 confirmed 参数。",
        "create_task.input.schema.json",
    ),
]
