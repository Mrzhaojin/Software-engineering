from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

OP_TO_TOOL = {
    "create": "create_task", "update": "update_task", "reschedule": "reschedule_task",
    "complete": "complete_task", "reopen": "reopen_task", "archive": "archive_task",
    "delete": "delete_task", "set_reminder": "set_reminder",
    "snooze_reminder": "snooze_reminder", "cancel_reminder": "cancel_reminder",
}


def backfill(db_path: str | Path) -> int:
    """为历史已消费提案补一条成功 tool_call，便于工具记录页展示确认后的真实执行。"""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    inserted = 0
    try:
        rows = conn.execute(
            "SELECT p.proposal_id, p.session_id, p.operation, p.created_at, i.item_index, i.target_id, i.payload_json "
            "FROM proposals p JOIN proposal_items i ON i.proposal_id=p.proposal_id "
            "WHERE p.status='consumed' ORDER BY p.created_at ASC, i.item_index ASC"
        ).fetchall()
        for row in rows:
            name = OP_TO_TOOL.get(row["operation"], row["operation"])
            exists = conn.execute(
                "SELECT 1 FROM tool_calls WHERE session_id=? AND name=? AND status='ok' AND arguments_json=? LIMIT 1",
                (row["session_id"], name, row["payload_json"]),
            ).fetchone()
            if exists:
                continue
            payload = json.loads(row["payload_json"] or "{}")
            result: dict = {"operation": row["operation"], "backfilled": True}
            if row["target_id"] is not None:
                task = conn.execute("SELECT task_id, title, course, due_at, priority, status FROM tasks WHERE task_id=?", (row["target_id"],)).fetchone()
                if task is not None:
                    result["task"] = dict(task)
            conn.execute(
                "INSERT INTO tool_calls(session_id, message_id, name, arguments_json, result_json, status, error_code, duration_ms, created_at) "
                "VALUES (?, NULL, ?, ?, ?, 'ok', NULL, 0, ?)",
                (row["session_id"], name, row["payload_json"], json.dumps(result, ensure_ascii=False), row["created_at"]),
            )
            inserted += 1
        conn.commit()
        return inserted
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill success tool traces for consumed proposals")
    parser.add_argument("--db", default="db/studyagent.db")
    args = parser.parse_args(argv)
    print(f"backfilled={backfill(args.db)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
