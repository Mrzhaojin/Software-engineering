from __future__ import annotations

import logging
import sqlite3
from typing import Any, Protocol

from .context import ToolContext
from .errors import ToolError, db_error_envelope, error_envelope

logger = logging.getLogger(__name__)


class Tool(Protocol):
    name: str

    def execute(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        ...


class AbstractTool:
    """Template Method: validate keys -> run -> uniform error envelope."""

    name = ""
    allowed_args: frozenset[str] = frozenset()

    def execute(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        try:
            self.validate(args)
            return self.run(ctx, args)
        except ToolError as exc:
            return exc.to_envelope()
        except sqlite3.OperationalError as exc:
            return db_error_envelope(exc)
        except sqlite3.DatabaseError:
            return error_envelope("DB_ERROR", "数据库操作失败")
        except Exception:
            logger.exception("tool %s failed", self.name)
            return error_envelope("INTERNAL_ERROR", "工具执行时发生内部错误")

    def validate(self, args: dict[str, Any]) -> None:
        """Hook: structural validation before the template dispatches to run()."""
        if not isinstance(args, dict):
            raise ToolError("INVALID_ARGUMENT", "工具参数必须是 JSON 对象")
        unknown = set(args) - set(self.allowed_args)
        if unknown:
            raise ToolError(
                "INVALID_ARGUMENT",
                f"未知参数：{', '.join(sorted(unknown))}",
            )

    def run(self, ctx: ToolContext, args: dict[str, Any]) -> dict:
        raise NotImplementedError
