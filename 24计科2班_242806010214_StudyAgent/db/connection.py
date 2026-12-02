from __future__ import annotations

import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "db" / "studyagent.db"


def connect(db_path: str | Path = DEFAULT_DB_PATH, *, timeout: float = 5.0) -> sqlite3.Connection:
    """Open a SQLite connection with row access by name and sane pragmas."""
    conn = sqlite3.connect(
        str(db_path),
        isolation_level=None,
        timeout=timeout,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn
