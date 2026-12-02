from __future__ import annotations

import logging
import sqlite3

from .context import ToolContext
from .errors import ToolError, db_error_envelope, error_envelope, ok
from .normalize import normalize_payload, normalize_status, normalize_text

logger = logging.getLogger(__name__)

TASK_COLUMNS = "task_id, title, course, due_at, priority, status, created_at"

LIST_SQL = f"""
SELECT {TASK_COLUMNS}
FROM tasks
WHERE (? IS NULL OR status = ?)
  AND (? IS NULL OR lower(trim(course)) = lower(trim(?)))
ORDER BY CASE status WHEN 'todo' THEN 0 WHEN 'doing' THEN 1 ELSE 2 END,
         due_at ASC,
         CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
         task_id ASC
"""

DUP_SQL = f"""
SELECT {TASK_COLUMNS}
FROM tasks
WHERE lower(trim(title)) = lower(trim(?))
  AND lower(trim(course)) = lower(trim(?))
  AND due_at = ?
"""

INSERT_SQL = """
INSERT INTO tasks (title, course, due_at, priority, status)
VALUES (?, ?, ?, ?, 'todo')
"""

SELECT_ONE_SQL = f"SELECT {TASK_COLUMNS} FROM tasks WHERE task_id = ?"


def get_tasks(
    ctx: ToolContext,
    *,
    status: str | None = None,
    course: str | None = None,
) -> dict:
    """Read the user's tasks, optionally filtered by status and course."""
    try:
        status_value = normalize_status(status) if status is not None else None
        course_value = (
            normalize_text(course, "course", 60) if course is not None else None
        )
        rows = ctx.conn.execute(
            LIST_SQL, (status_value, status_value, course_value, course_value)
        ).fetchall()
        items = [dict(row) for row in rows]
        return ok({"items": items, "count": len(items)})
    except ToolError as exc:
        return exc.to_envelope()
    except sqlite3.OperationalError as exc:
        return db_error_envelope(exc)
    except sqlite3.DatabaseError:
        return error_envelope("DB_ERROR", "读取待办数据失败")
    except Exception:
        logger.exception("get_tasks failed")
        return error_envelope("INTERNAL_ERROR", "查询待办时发生内部错误")


def _safe_rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def create_task(
    ctx: ToolContext,
    *,
    title: str,
    course: str,
    due_at: str,
    priority: str,
) -> dict:
    """Insert a task after the runtime has verified user confirmation.

    The four arguments are deliberately the only inputs: there is no
    ``confirmed`` flag the model could set, and the runtime matches the
    normalized payload against a confirmed proposal item.
    """
    try:
        payload = normalize_payload(
            {"title": title, "course": course, "due_at": due_at, "priority": priority}
        )
    except ToolError as exc:
        return exc.to_envelope()

    conn = ctx.conn

    # Read-only duplicate check before confirmation: no write happens, and C14
    # must return the existing task id even if the proposal is already consumed.
    try:
        existing = conn.execute(
            DUP_SQL, (payload["title"], payload["course"], payload["due_at"])
        ).fetchone()
    except sqlite3.OperationalError as exc:
        return db_error_envelope(exc)
    except sqlite3.DatabaseError:
        return error_envelope("DB_ERROR", "读取待办数据失败")
    if existing is not None:
        return ok(
            {"task_id": existing["task_id"], "duplicate": True, "task": dict(existing)}
        )

    try:
        proposal, index = ctx.confirmations.find_confirmed(ctx.session_id, payload)
    except ToolError as exc:
        return exc.to_envelope()
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        return db_error_envelope(exc)

    try:
        existing = conn.execute(
            DUP_SQL, (payload["title"], payload["course"], payload["due_at"])
        ).fetchone()
        if existing is not None:
            conn.execute("COMMIT")
            return ok(
                {"task_id": existing["task_id"], "duplicate": True, "task": dict(existing)}
            )

        cursor = conn.execute(
            INSERT_SQL,
            (payload["title"], payload["course"], payload["due_at"], payload["priority"]),
        )
        task_id = cursor.lastrowid
        if task_id is None:
            raise sqlite3.DatabaseError("inserted task has no id")
        row = conn.execute(SELECT_ONE_SQL, (task_id,)).fetchone()
        if row is None:
            raise sqlite3.DatabaseError("inserted task not found")
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        _safe_rollback(conn)
        existing = conn.execute(
            DUP_SQL, (payload["title"], payload["course"], payload["due_at"])
        ).fetchone()
        if existing is not None:
            return ok(
                {"task_id": existing["task_id"], "duplicate": True, "task": dict(existing)}
            )
        return error_envelope("DB_ERROR", "写入待办失败")
    except sqlite3.OperationalError as exc:
        _safe_rollback(conn)
        return db_error_envelope(exc)
    except sqlite3.DatabaseError:
        _safe_rollback(conn)
        return error_envelope("DB_ERROR", "写入待办失败")
    except Exception:
        _safe_rollback(conn)
        logger.exception("create_task failed")
        return error_envelope("INTERNAL_ERROR", "创建待办时发生内部错误")

    try:
        ctx.confirmations.consume(proposal.proposal_id, index)
    except Exception:
        logger.exception("failed to consume confirmation item")

    return ok({"task_id": task_id, "duplicate": False, "task": dict(row)})
