from __future__ import annotations

import argparse
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SEED_BASE_DATE = date(2026, 11, 6)


def seed_tenant_tasks(
    db_path: str | Path,
    username: str,
    *,
    from_tenant: int = 1,
    refresh_due: bool = False,
    target_date: date | None = None,
) -> dict[str, int | str]:
    """Copy demo tasks from a source tenant into a user's personal tenant.

    Idempotent: tasks already present in the target tenant are skipped by the
    per-tenant unique index. With refresh_due, due_at is shifted from the seed
    base date (2026-11-06) to target_date/today so the demo tasks are not stale.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        user = conn.execute("SELECT user_id, tenant_id, username FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if user is None:
            raise SystemExit(f"用户不存在：{username}")
        target_user, target_tenant = int(user["user_id"]), int(user["tenant_id"])
        if target_tenant == from_tenant:
            return {"username": username, "tenant_id": target_tenant, "copied": 0, "total": 0}
        rows = conn.execute("SELECT * FROM tasks WHERE tenant_id=? ORDER BY task_id", (from_tenant,)).fetchall()
        shift = ((target_date or date.today()) - SEED_BASE_DATE) if refresh_due else timedelta(0)
        copied = 0
        for row in rows:
            due = date.fromisoformat(row["due_at"]) + shift
            before = conn.total_changes
            conn.execute(
                "INSERT OR IGNORE INTO tasks(tenant_id, created_by, title, course, due_at, priority, status, notes, tags, created_at, updated_at, completed_at, archived_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    target_tenant, target_user, row["title"], row["course"], due.isoformat(),
                    row["priority"], row["status"], row["notes"] or "", row["tags"] or "",
                    row["created_at"], row["updated_at"], row["completed_at"], row["archived_at"],
                ),
            )
            copied += conn.total_changes - before
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM tasks WHERE tenant_id=?", (target_tenant,)).fetchone()[0]
        return {"username": username, "tenant_id": target_tenant, "copied": copied, "total": int(total)}
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy demo tasks into a user's personal tenant")
    parser.add_argument("--db", default="db/studyagent.db")
    parser.add_argument("--username", required=True)
    parser.add_argument("--from-tenant", type=int, default=1)
    parser.add_argument("--refresh-due", action="store_true")
    args = parser.parse_args(argv)
    result = seed_tenant_tasks(args.db, args.username, from_tenant=args.from_tenant, refresh_due=args.refresh_due)
    print(f"user={result['username']} tenant={result['tenant_id']} copied={result['copied']} total={result['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
