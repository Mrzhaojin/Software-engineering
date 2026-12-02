from __future__ import annotations

import argparse
from pathlib import Path

from .connection import DEFAULT_DB_PATH, connect

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SEED_PATH = Path(__file__).with_name("seed.sql")


def _remove_db_files(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix)
        if candidate.exists():
            candidate.unlink()


def init_db(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    reset: bool = False,
    seed: bool = True,
) -> Path:
    """Create the schema (and seed data for an empty database).

    With reset=True the database file is deleted first, which is what the
    evaluation and demo flows use to get a deterministic baseline.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if reset:
        _remove_db_files(path)

    conn = connect(path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        if seed:
            count = conn.execute("SELECT COUNT(*) FROM assignments").fetchone()[0]
            if count == 0:
                conn.executescript(SEED_PATH.read_text(encoding="utf-8"))
    finally:
        conn.close()
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize the StudyAgent SQLite database")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="database file path")
    parser.add_argument("--reset", action="store_true", help="delete the existing database first")
    parser.add_argument("--no-seed", action="store_true", help="create schema only")
    args = parser.parse_args(argv)
    path = init_db(args.db, reset=args.reset, seed=not args.no_seed)
    print(f"initialized: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
