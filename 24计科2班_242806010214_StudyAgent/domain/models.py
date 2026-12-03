from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Assignment:
    assignment_id: int
    course: str
    title: str
    description: str
    due_at: str
    status: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Task:
    task_id: int
    title: str
    course: str
    due_at: str
    priority: str
    status: str
    created_at: str

    def to_dict(self) -> dict:
        return asdict(self)
