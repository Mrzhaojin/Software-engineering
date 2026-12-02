from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class ToolContext:
    """Everything the tool functions need that is not a model-supplied argument."""

    conn: Any
    confirmations: Any
    session_id: str
    today: date = field(default_factory=date.today)
