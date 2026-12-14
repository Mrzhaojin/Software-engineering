from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from auth.context import TenantContext


class TaskError(Exception):
    code = "TASK_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class TaskNotFound(TaskError):
    code = "TASK_NOT_FOUND"


class TaskValidationError(TaskError):
    code = "INVALID_TASK"


@dataclass(frozen=True)
class TaskRecord:
    task_id: int
    title: str
    course: str
    due_at: str
    priority: str
    status: str
    notes: str
    tags: str
    created_at: str
    updated_at: str
    completed_at: str | None
    archived_at: str | None


def _to_record(row: sqlite3.Row) -> TaskRecord:
    return TaskRecord(
        task_id=row["task_id"],
        title=row["title"],
        course=row["course"],
        due_at=row["due_at"],
        priority=row["priority"],
        status=row["status"],
        notes=row["notes"],
        tags=row["tags"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
        archived_at=row["archived_at"],
    )


class TenantTaskRepository:
    """任务仓储：每一条 SQL 都强制 tenant_id，跨租户一律 TASK_NOT_FOUND。"""

    COLUMNS = (
        "task_id, title, course, due_at, priority, status, notes, tags, "
        "created_at, updated_at, completed_at, archived_at"
    )
    UPDATABLE = {"title", "course", "due_at", "priority", "notes", "tags"}

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._conn = conn
        self._ctx = context

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _clean_text(value: str, name: str, low: int, high: int) -> str:
        text = (value or "").strip()
        if not (low <= len(text) <= high):
            raise TaskValidationError(f"{name}长度需为 {low}–{high}")
        return text

    @staticmethod
    def _validate_due_at(value: str) -> str:
        text = (value or "").strip()
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            raise TaskValidationError("due_at 必须是 YYYY-MM-DD") from None
        if parsed.isoformat() != text:
            raise TaskValidationError("due_at 必须是 YYYY-MM-DD")
        return text

    def _fetch(self, task_id: int) -> TaskRecord:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM tasks WHERE task_id = ? AND tenant_id = ?",
            (task_id, self._ctx.tenant_id),
        ).fetchone()
        if row is None:
            raise TaskNotFound("任务不存在")
        return _to_record(row)

    def get(self, task_id: int) -> TaskRecord:
        return self._fetch(task_id)

    def list(
        self,
        *,
        status: str | None = None,
        course: str | None = None,
        include_archived: bool = False,
        limit: int = 100,
    ) -> list[TaskRecord]:
        if status is not None and status not in {"todo", "doing", "done"}:
            raise TaskValidationError("status 只能是 todo/doing/done")
        clauses = ["tenant_id = ?"]
        params: list[Any] = [self._ctx.tenant_id]
        if not include_archived:
            clauses.append("archived_at IS NULL")
        if status:
            clauses.append("status = ?")
            params.append(status)
        if course:
            clauses.append("lower(trim(course)) = lower(trim(?))")

            params.append(course)
        params.append(max(1, min(int(limit), 500)))
        rows = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM tasks WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE status WHEN 'todo' THEN 0 WHEN 'doing' THEN 1 ELSE 2 END, "
            "due_at ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, task_id ASC "
            "LIMIT ?",
            params,
        ).fetchall()
        return [_to_record(row) for row in rows]

    def find_duplicate(self, title: str, course: str, due_at: str) -> TaskRecord | None:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM tasks WHERE tenant_id = ? "
            "AND lower(trim(title)) = lower(trim(?)) "
            "AND lower(trim(course)) = lower(trim(?)) AND due_at = ?",
            (self._ctx.tenant_id, title, course, due_at),
        ).fetchone()
        return _to_record(row) if row is not None else None

    def create(
        self,
        *,
        title: str,
        course: str,
        due_at: str,
        priority: str = "medium",
        notes: str = "",
        tags: str = "",
    ) -> TaskRecord:
        title = self._clean_text(title, "title", 1, 100)
        course = self._clean_text(course, "course", 1, 60)
        due_at = self._validate_due_at(due_at)
        if priority not in {"high", "medium", "low"}:
            raise TaskValidationError("priority 只能是 high/medium/low")
        notes = (notes or "").strip()
        tags = (tags or "").strip()
        if len(notes) > 1000 or len(tags) > 200:
            raise TaskValidationError("notes 最多 1000 字，tags 最多 200 字")
        try:
            cursor = self._conn.execute(
                "INSERT INTO tasks(tenant_id, created_by, title, course, due_at, priority, status, notes, tags) "
                "VALUES (?, ?, ?, ?, ?, ?, 'todo', ?, ?)",
                (self._ctx.tenant_id, self._ctx.user_id, title, course, due_at, priority, notes, tags),
            )
        except sqlite3.IntegrityError:
            raise TaskValidationError("同一租户下已存在相同标题/课程/截止日的任务", "DUPLICATE_TASK") from None
        task_id = cursor.lastrowid
        if task_id is None:
            raise sqlite3.DatabaseError("inserted task has no id")
        return self._fetch(task_id)

    def update(self, task_id: int, **changes: Any) -> TaskRecord:
        unknown = set(changes) - self.UPDATABLE
        if unknown:
            raise TaskValidationError(f"不允许修改字段: {','.join(sorted(unknown))}")
        if not changes:
            raise TaskValidationError("没有要修改的字段")
        normalized: dict[str, Any] = {}
        if "title" in changes:
            normalized["title"] = self._clean_text(str(changes["title"]), "title", 1, 100)
        if "course" in changes:
            normalized["course"] = self._clean_text(str(changes["course"]), "course", 1, 60)
        if "due_at" in changes:
            normalized["due_at"] = self._validate_due_at(str(changes["due_at"]))
        if "priority" in changes:
            if changes["priority"] not in {"high", "medium", "low"}:
                raise TaskValidationError("priority 只能是 high/medium/low")
            normalized["priority"] = changes["priority"]
        if "notes" in changes:
            notes = str(changes["notes"] or "").strip()
            if len(notes) > 1000:
                raise TaskValidationError("notes 最多 1000 字")
            normalized["notes"] = notes
        if "tags" in changes:
            tags = str(changes["tags"] or "").strip()
            if len(tags) > 200:
                raise TaskValidationError("tags 最多 200 字")
            normalized["tags"] = tags
        normalized["updated_at"] = self._now()
        assignments = ", ".join(f"{key} = ?" for key in normalized)
        params = list(normalized.values()) + [task_id, self._ctx.tenant_id]
        try:
            cursor = self._conn.execute(
                f"UPDATE tasks SET {assignments} WHERE task_id = ? AND tenant_id = ?",
                params,
            )
        except sqlite3.IntegrityError:
            raise TaskValidationError("修改后与现有任务重复", "DUPLICATE_TASK") from None
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在")
        return self._fetch(task_id)

    def reschedule(self, task_id: int, new_due_at: str) -> TaskRecord:
        return self.update(task_id, due_at=self._validate_due_at(new_due_at))

    def complete(self, task_id: int) -> TaskRecord:
        now = self._now()
        cursor = self._conn.execute(
            "UPDATE tasks SET status='done', completed_at=?, updated_at=? "
            "WHERE task_id=? AND tenant_id=? AND archived_at IS NULL",
            (now, now, task_id, self._ctx.tenant_id),
        )
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在或已归档")
        return self._fetch(task_id)

    def reopen(self, task_id: int) -> TaskRecord:
        now = self._now()
        cursor = self._conn.execute(
            "UPDATE tasks SET status='todo', completed_at=NULL, updated_at=? "
            "WHERE task_id=? AND tenant_id=? AND archived_at IS NULL",
            (now, task_id, self._ctx.tenant_id),
        )
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在或已归档")
        return self._fetch(task_id)

    def archive(self, task_id: int) -> TaskRecord:
        now = self._now()
        cursor = self._conn.execute(
            "UPDATE tasks SET archived_at=COALESCE(archived_at, ?), updated_at=? "
            "WHERE task_id=? AND tenant_id=?",
            (now, now, task_id, self._ctx.tenant_id),
        )
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在")
        return self._fetch(task_id)

    def unarchive(self, task_id: int) -> TaskRecord:
        cursor = self._conn.execute(
            "UPDATE tasks SET archived_at=NULL, updated_at=? WHERE task_id=? AND tenant_id=?",
            (self._now(), task_id, self._ctx.tenant_id),
        )
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在")
        return self._fetch(task_id)

    def delete(self, task_id: int) -> None:
        cursor = self._conn.execute("DELETE FROM tasks WHERE task_id=? AND tenant_id=?", (task_id, self._ctx.tenant_id))
        if cursor.rowcount == 0:
            raise TaskNotFound("任务不存在")
