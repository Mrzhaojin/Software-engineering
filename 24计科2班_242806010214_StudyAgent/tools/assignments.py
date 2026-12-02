from __future__ import annotations

import logging
import sqlite3

from .context import ToolContext
from .errors import ToolError, db_error_envelope, error_envelope, ok
from .normalize import normalize_text, parse_date

logger = logging.getLogger(__name__)

SQL = """
SELECT assignment_id, course, title, description, due_at, status
FROM assignments
WHERE (? IS NULL OR lower(trim(course)) = lower(trim(?)))
  AND (? IS NULL OR due_at <= ?)
ORDER BY due_at ASC, assignment_id ASC
"""


def get_assignments(
    ctx: ToolContext,
    *,
    course: str | None = None,
    due_before: str | None = None,
) -> dict:
    """Read course assignments, optionally filtered by course and due date."""
    try:
        course_value = (
            normalize_text(course, "course", 60) if course is not None else None
        )
        due_value = (
            parse_date(due_before, "due_before").isoformat()
            if due_before is not None
            else None
        )
        rows = ctx.conn.execute(
            SQL, (course_value, course_value, due_value, due_value)
        ).fetchall()
        items = [dict(row) for row in rows]
        return ok({"items": items, "count": len(items)})
    except ToolError as exc:
        return exc.to_envelope()
    except sqlite3.OperationalError as exc:
        return db_error_envelope(exc)
    except sqlite3.DatabaseError:
        return error_envelope("DB_ERROR", "读取作业数据失败")
    except Exception:
        logger.exception("get_assignments failed")
        return error_envelope("INTERNAL_ERROR", "查询作业时发生内部错误")
