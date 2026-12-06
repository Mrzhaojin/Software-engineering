#!/usr/bin/env python3
"""Evaluation-only fault server for C17/C18.

Usage (PowerShell):
  $env:STUDYAGENT_DB='eval/run.db'
  $env:STUDYAGENT_TODAY='2026-11-06'
  python eval/fault_server.py --fault timeout   # C17: get_assignments -> TIMEOUT
  python eval/fault_server.py --fault db_error  # C18: create_task -> DB_ERROR
"""
from __future__ import annotations

import argparse
import os

from app import create_app
from tools.errors import error_envelope


class FailingTool:
    def __init__(self, name: str, code: str, message: str) -> None:
        self.name = name
        self.code = code
        self.message = message

    def execute(self, ctx, args):
        return error_envelope(self.code, self.message)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fault", choices=("timeout", "db_error"), required=True)
    parser.add_argument("--port", type=int, default=5001)
    args = parser.parse_args()

    app = create_app()
    registry = app.extensions["studyagent"]["agent"].tools
    if args.fault == "timeout":
        registry.register(FailingTool("get_assignments", "TIMEOUT", "工具调用超时（C17 故障注入）"))
        print("C17 fault: get_assignments -> TIMEOUT")
    else:
        registry.register(FailingTool("create_task", "DB_ERROR", "数据库写入失败（C18 故障注入）"))
        print("C18 fault: create_task -> DB_ERROR")
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
