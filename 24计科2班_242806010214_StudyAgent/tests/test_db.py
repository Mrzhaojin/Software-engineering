from __future__ import annotations

import sqlite3

import pytest

from db.init import SEED_PATH


def test_seed_counts(conn):
    assert conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 4


def test_due_before_returns_three(conn):
    rows = conn.execute(
        "SELECT title FROM assignments WHERE due_at <= ? ORDER BY due_at",
        ("2026-11-15",),
    ).fetchall()
    assert [row["title"] for row in rows] == ["链表实验报告", "SQL综合练习", "用例建模作业"]


def test_seed_sql_is_idempotent(conn):
    seed = SEED_PATH.read_text(encoding="utf-8")
    conn.executescript(seed)
    conn.executescript(seed)
    assert conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 4


def test_duplicate_task_is_blocked_by_unique_index(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tasks (title, course, due_at, priority, status) VALUES (?, ?, ?, ?, ?)",
            ("复习链表基本操作", "数据结构", "2026-11-08", "high", "todo"),
        )


def test_invalid_status_is_blocked(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO tasks (title, course, due_at, priority, status) VALUES (?, ?, ?, ?, ?)",
            ("x", "y", "2026-01-01", "high", "deleted"),
        )
