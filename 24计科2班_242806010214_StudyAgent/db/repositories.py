from __future__ import annotations

import sqlite3
from typing import Any, Protocol

from domain.models import Assignment, Task


class AssignmentRepository(Protocol):
    def find(self, course: str | None = None, due_before: str | None = None) -> list[Assignment]:
        ...

    def find_by_id(self, assignment_id: int) -> Assignment | None:
        ...


class TaskRepository(Protocol):
    def list(self, status: str | None = None, course: str | None = None) -> list[Task]:
        ...

    def find_duplicate(self, title: str, course: str, due_at: str) -> Task | None:
        ...

    def insert(self, title: str, course: str, due_at: str, priority: str) -> Task:
        ...

    def get(self, task_id: int) -> Task | None:
        ...


def _assignment(row: sqlite3.Row) -> Assignment:
    return Assignment(
        assignment_id=row["assignment_id"],
        course=row["course"],
        title=row["title"],
        description=row["description"],
        due_at=row["due_at"],
        status=row["status"],
    )


def _task(row: sqlite3.Row) -> Task:
    return Task(
        task_id=row["task_id"],
        title=row["title"],
        course=row["course"],
        due_at=row["due_at"],
        priority=row["priority"],
        status=row["status"],
        created_at=row["created_at"],
    )


class SqliteAssignmentRepository:
    """SQLite adapter for the read-only assignment aggregate."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def find(self, course: str | None = None, due_before: str | None = None) -> list[Assignment]:
        rows = self._conn.execute(
            """
            SELECT assignment_id, course, title, description, due_at, status
            FROM assignments
            WHERE (? IS NULL OR lower(trim(course)) = lower(trim(?)))
              AND (? IS NULL OR due_at <= ?)
            ORDER BY due_at ASC, assignment_id ASC
            """,
            (course, course, due_before, due_before),
        ).fetchall()
        return [_assignment(row) for row in rows]

    def find_by_id(self, assignment_id: int) -> Assignment | None:
        row = self._conn.execute(
            """
            SELECT assignment_id, course, title, description, due_at, status
            FROM assignments WHERE assignment_id = ?
            """,
            (assignment_id,),
        ).fetchone()
        return _assignment(row) if row is not None else None


class SqliteTaskRepository:
    """SQLite adapter for the user's task aggregate."""

    COLUMNS = "task_id, title, course, due_at, priority, status, created_at"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def list(self, status: str | None = None, course: str | None = None) -> list[Task]:
        rows = self._conn.execute(
            f"""
            SELECT {self.COLUMNS} FROM tasks
            WHERE (? IS NULL OR status = ?)
              AND (? IS NULL OR lower(trim(course)) = lower(trim(?)))
            ORDER BY CASE status WHEN 'todo' THEN 0 WHEN 'doing' THEN 1 ELSE 2 END,
                     due_at ASC,
                     CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                     task_id ASC
            """,
            (status, status, course, course),
        ).fetchall()
        return [_task(row) for row in rows]

    def find_duplicate(self, title: str, course: str, due_at: str) -> Task | None:
        row = self._conn.execute(
            f"""
            SELECT {self.COLUMNS} FROM tasks
            WHERE lower(trim(title)) = lower(trim(?))
              AND lower(trim(course)) = lower(trim(?))
              AND due_at = ?
            """,
            (title, course, due_at),
        ).fetchone()
        return _task(row) if row is not None else None

    def insert(self, title: str, course: str, due_at: str, priority: str) -> Task:
        cursor = self._conn.execute(
            "INSERT INTO tasks (title, course, due_at, priority, status) VALUES (?, ?, ?, ?, 'todo')",
            (title, course, due_at, priority),
        )
        task_id = cursor.lastrowid
        if task_id is None:
            raise sqlite3.DatabaseError("inserted task has no id")
        task = self.get(task_id)
        if task is None:
            raise sqlite3.DatabaseError("inserted task not found")
        return task

    def get(self, task_id: int) -> Task | None:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        return _task(row) if row is not None else None
