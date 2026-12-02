from __future__ import annotations

import sqlite3
from typing import Any


class ToolError(Exception):
    """A business error that can be returned to the model as JSON."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        field: str | None = None,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
        self.retryable = retryable
        self.details = details or {}

    def to_error(self) -> dict[str, Any]:
        error: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.field:
            error["field"] = self.field
        if self.details:
            error["details"] = self.details
        return error

    def to_envelope(self) -> dict[str, Any]:
        return {"ok": False, "error": self.to_error()}


def ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def error_envelope(
    code: str,
    message: str,
    *,
    field: str | None = None,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ToolError(
        code, message, field=field, retryable=retryable, details=details
    ).to_envelope()


def db_error_envelope(exc: sqlite3.Error) -> dict[str, Any]:
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return error_envelope("DB_BUSY", "数据库忙，请稍后重试", retryable=True)
    if "timeout" in text:
        return error_envelope("TIMEOUT", "数据库操作超时，请稍后重试", retryable=True)
    return error_envelope("DB_ERROR", "数据库操作失败")
