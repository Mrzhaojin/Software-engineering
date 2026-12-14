from __future__ import annotations

import sqlite3
from typing import Any

from auth.context import TenantContext
from db.session_repository import (
    DEFAULT_SESSION_TITLE,
    SessionRepository,
    SessionValidationError,
)

DEFAULT_HISTORY_LIMIT = 50


class SessionService:
    """多会话应用服务：会话 CRUD + 消息历史，全部经 SessionRepository 做租户/用户隔离。

    返回值均为可直接 JSON 序列化的 dict（会话/消息记录来自 Repository 的 dataclass）。
    """

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._conn = conn
        self._ctx = context
        self._repo = SessionRepository(conn, context)

    def create_session(self, title: str = DEFAULT_SESSION_TITLE) -> dict[str, Any]:
        return self._repo.create(title).to_dict()

    def list_sessions(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return [session.to_dict() for session in self._repo.list(include_archived=include_archived)]

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._repo.get(session_id).to_dict()

    def get_session_with_messages(
        self,
        session_id: str,
        *,
        limit: int | None = DEFAULT_HISTORY_LIMIT,
    ) -> dict[str, Any]:
        session = self._repo.get(session_id)
        messages = self._repo.list_messages(session_id, limit=limit)
        return {
            "session": session.to_dict(),
            "messages": [message.to_dict() for message in messages],
        }

    def rename(self, session_id: str, title: str) -> dict[str, Any]:
        return self._repo.rename(session_id, title).to_dict()

    def pin(self, session_id: str, pinned: bool = True) -> dict[str, Any]:
        return self._repo.set_pinned(session_id, pinned).to_dict()

    def archive(self, session_id: str) -> dict[str, Any]:
        return self._repo.archive(session_id).to_dict()

    def unarchive(self, session_id: str) -> dict[str, Any]:
        return self._repo.unarchive(session_id).to_dict()

    def delete(self, session_id: str) -> dict[str, Any]:
        self._repo.delete(session_id)
        return {"deleted": True, "session_id": session_id}

    def append_message(self, session_id: str, role: str, content: str) -> dict[str, Any]:
        return self._repo.append_message(session_id, role, content).to_dict()

    def append_exchange(
        self,
        session_id: str,
        user_text: str,
        assistant_text: str | None = None,
    ) -> dict[str, Any]:
        """追加一轮问答（user + 可选 assistant），并推进会话 last_message_at。"""
        if not isinstance(user_text, str) or not user_text.strip():
            raise SessionValidationError("用户消息不能为空")
        messages = [self._repo.append_message(session_id, "user", user_text)]
        if assistant_text is not None:
            messages.append(self._repo.append_message(session_id, "assistant", assistant_text))
        return {
            "session": self._repo.get(session_id).to_dict(),
            "messages": [message.to_dict() for message in messages],
        }
