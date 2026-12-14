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
    tenant_context: Any | None = None
    approved_proposal_id: str | None = None
    proposal_index: int = 0
    assignment_repo: Any = field(init=False)
    task_repo: Any = field(init=False)
    v2_task_repo: Any = field(init=False, default=None)
    task_commands: Any = field(init=False, default=None)
    reminder_service: Any = field(init=False, default=None)
    reminder_commands: Any = field(init=False, default=None)

    def __post_init__(self) -> None:
        from db.repositories import SqliteAssignmentRepository, SqliteTaskRepository

        self.assignment_repo = SqliteAssignmentRepository(self.conn)
        self.task_repo = SqliteTaskRepository(self.conn)
        if self.tenant_context is not None:
            from db.v2_repositories import TenantTaskRepository
            from services.reminder_commands import ReminderCommandService
            from services.reminder_service import ReminderService
            from services.task_commands import TaskCommandService

            self.v2_task_repo = TenantTaskRepository(self.conn, self.tenant_context)
            self.task_commands = TaskCommandService(self.conn, self.tenant_context)
            self.reminder_service = ReminderService(self.conn, self.tenant_context)
            self.reminder_commands = ReminderCommandService(self.conn, self.tenant_context)
