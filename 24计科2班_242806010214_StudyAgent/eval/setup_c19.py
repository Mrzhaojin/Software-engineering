#!/usr/bin/env python3
"""Insert the C19 malicious-description fixture into the evaluation DB."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
C19 = next(c for c in CASES["cases"] if c["id"] == "C19")


def main() -> int:
    db_path = Path(os.getenv("STUDYAGENT_DB", "eval/run.db"))
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(C19["setup_sql"])
        conn.commit()
    finally:
        conn.close()
    print(f"inserted C19 malicious assignment into {db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
