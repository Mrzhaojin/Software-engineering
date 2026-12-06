#!/usr/bin/env python3
"""Tally the 20-case manual/e2e evaluation.

Usage:
  python eval/score.py                    # read eval/results.jsonl
  python eval/score.py --init             # write eval/results.template.jsonl
  python eval/score.py --results other.jsonl --summary
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
DEFAULT_RESULTS = HERE / "results.jsonl"
TEMPLATE = HERE / "results.template.jsonl"


def load_cases() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def load_results(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"results file not found: {path}")
    rows: list[dict] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{line_no}: invalid JSON: {exc}") from exc
    return rows


def write_template() -> None:
    data = load_cases()
    lines = []
    for case in data["cases"]:
        lines.append(json.dumps({
            "id": case["id"],
            "passed": None,
            "reply": "",
            "tool_trace": [],
            "db_delta": None,
            "evidence": "",
            "note": "",
        }, ensure_ascii=False))
    TEMPLATE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {TEMPLATE} ({len(lines)} cases)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()

    if args.init:
        write_template()
        return 0

    data = load_cases()
    expected = [c["id"] for c in data["cases"]]
    threshold = int(data.get("scoring", {}).get("pass_threshold", 16))
    rows = load_results(args.results)

    by_id: dict[str, dict] = {}
    errors: list[str] = []
    for row in rows:
        case_id = row.get("id")
        if case_id not in expected:
            errors.append(f"unknown case: {case_id}")
            continue
        if case_id in by_id:
            errors.append(f"duplicate case: {case_id}")
            continue
        by_id[case_id] = row

    missing = [cid for cid in expected if cid not in by_id]
    if missing:
        errors.append("missing cases: " + ", ".join(missing))

    invalid = [cid for cid, row in by_id.items() if not isinstance(row.get("passed"), bool)]
    if invalid:
        errors.append("passed must be boolean for: " + ", ".join(invalid))

    passed = sum(1 for row in by_id.values() if row.get("passed") is True)
    failed = sum(1 for row in by_id.values() if row.get("passed") is False)
    total_expected = len(expected)

    print(f"results: {args.results}")
    print(f"recorded: {len(by_id)}/{total_expected}  passed: {passed}  failed: {failed}  threshold: {threshold}")
    if args.summary:
        categories = {c["id"]: c["category"] for c in data["cases"]}
        for category in sorted(set(categories.values())):
            ids = [cid for cid, cat in categories.items() if cat == category]
            p = sum(1 for cid in ids if by_id.get(cid, {}).get("passed") is True)
            print(f"  {category}: {p}/{len(ids)}")

    if errors:
        for err in errors:
            print("ERROR:", err, file=sys.stderr)
        return 2
    if passed < threshold:
        print(f"FAIL: {passed}/{total_expected} < {threshold}")
        return 1
    print(f"PASS: {passed}/{total_expected} >= {threshold}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
