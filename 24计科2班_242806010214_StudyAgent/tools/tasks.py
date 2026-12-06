from __future__ import annotations

import logging
import sqlite3
from typing import Any

from .base import AbstractTool
from .context import ToolContext
from .errors import ToolError, db_error_envelope, error_envelope, ok
from .normalize import normalize_payload, normalize_status, normalize_text

logger = logging.getLogger(__name__)


class GetTasksTool(AbstractTool):
    name = "get_tasks"
    allowed_args = frozenset({"status", "course"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        status = (
            normalize_status(args.get("status")) if args.get("status") is not None else None
        )
        course = (
            normalize_text(args.get("course"), "course", 60)
            if args.get("course") is not None
            else None
        )
        items = [item.to_dict() for item in ctx.task_repo.list(status, course)]
        return ok({"items": items, "count": len(items)})


class CreateTaskTool(AbstractTool):
    name = "create_task"
    allowed_args = frozenset({"title", "course", "due_at", "priority"})

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        payload = normalize_payload(
            {
                "title": args.get("title"),
                "course": args.get("course"),
                "due_at": args.get("due_at"),
                "priority": args.get("priority"),
            }
        )

        existing = ctx.task_repo.find_duplicate(
            payload["title"], payload["course"], payload["due_at"]
        )
        if existing is not None:
            return ok({"task_id": existing.task_id, "duplicate": True, "task": existing.to_dict()})

        proposal, index = ctx.confirmations.find_confirmed(ctx.session_id, payload)

        conn = ctx.conn
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            return db_error_envelope(exc)

        try:
            existing = ctx.task_repo.find_duplicate(
                payload["title"], payload["course"], payload["due_at"]
            )
            if existing is not None:
                conn.execute("COMMIT")
                return ok(
                    {"task_id": existing.task_id, "duplicate": True, "task": existing.to_dict()}
                )
            task = ctx.task_repo.insert(
                payload["title"], payload["course"], payload["due_at"], payload["priority"]
            )
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            _rollback(conn)
            existing = ctx.task_repo.find_duplicate(
                payload["title"], payload["course"], payload["due_at"]
            )
            if existing is not None:
                return ok(
                    {"task_id": existing.task_id, "duplicate": True, "task": existing.to_dict()}
                )
            return error_envelope("DB_ERROR", "写入待办失败")
        except sqlite3.OperationalError as exc:
            _rollback(conn)
            return db_error_envelope(exc)
        except sqlite3.DatabaseError:
            _rollback(conn)
            return error_envelope("DB_ERROR", "写入待办失败")

        # Deliberate ownership: the write command consumes its proposal after a
        # successful insert. Moving this to AgentLoop would allow a crash between
        # INSERT and consume to leave a replayable confirmed proposal.
        ctx.confirmations.consume(proposal.proposal_id, index)
        return ok({"task_id": task.task_id, "duplicate": False, "task": task.to_dict()})


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass
