from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class ToolContext:
    """Runtime dependencies injected into tools; repositories hide SQL."""

    conn: Any
    confirmations: Any
    session_id: str
    today: date = field(default_factory=date.today)
    assignment_repo: Any = field(init=False)
    task_repo: Any = field(init=False)

    def __post_init__(self) -> None:
        from db.repositories import SqliteAssignmentRepository, SqliteTaskRepository

        self.assignment_repo = SqliteAssignmentRepository(self.conn)
        self.task_repo = SqliteTaskRepository(self.conn)
