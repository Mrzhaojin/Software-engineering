from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from auth.context import TenantContext

DEFAULT_SESSION_TITLE = "新会话"
MESSAGE_ROLES = frozenset({"user", "assistant", "tool", "system"})
MAX_TITLE_LENGTH = 100
MAX_MESSAGE_LIMIT = 500


class SessionError(Exception):
    code = "SESSION_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class SessionNotFound(SessionError):
    """未知会话、跨租户/跨用户会话统一抛此异常。"""

    code = "SESSION_NOT_FOUND"


class SessionValidationError(SessionError):
    code = "INVALID_SESSION"


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    tenant_id: int
    user_id: int
    title: str
    pinned: bool
    archived: bool
    created_at: str
    last_message_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "title": self.title,
            "pinned": self.pinned,
            "archived": self.archived,
            "created_at": self.created_at,
            "last_message_at": self.last_message_at,
        }


@dataclass(frozen=True)
class MessageRecord:
    message_id: int
    session_id: str
    role: str
    content: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "session_id": self.session_id,
            "role": self.role,
            "content": self.content,
            "created_at": self.created_at,
        }


def _session_record(row: sqlite3.Row) -> SessionRecord:
    return SessionRecord(
        session_id=row["session_id"],
        tenant_id=row["tenant_id"],
        user_id=row["user_id"],
        title=row["title"],
        pinned=bool(row["pinned"]),
        archived=bool(row["archived"]),
        created_at=row["created_at"],
        last_message_at=row["last_message_at"],
    )


def _message_record(row: sqlite3.Row) -> MessageRecord:
    return MessageRecord(
        message_id=row["message_id"],
        session_id=row["session_id"],
        role=row["role"],
        content=row["content"],
        created_at=row["created_at"],
    )


class SessionRepository:
    """会话/消息仓储：每条 SQL 都强制 tenant_id + user_id，跨租户一律 SessionNotFound。"""

    COLUMNS = "session_id, tenant_id, user_id, title, pinned, archived, created_at, last_message_at"
    JOINT_MESSAGE_COLUMNS = "m.message_id, m.session_id, m.role, m.content, m.created_at"

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._conn = conn
        self._ctx = context

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _clean_title(title: str) -> str:
        if not isinstance(title, str):
            raise SessionValidationError("会话标题必须是字符串")
        text = title.strip()
        if not text:
            raise SessionValidationError("会话标题不能为空")
        if len(text) > MAX_TITLE_LENGTH:
            raise SessionValidationError(f"会话标题最多 {MAX_TITLE_LENGTH} 字")
        return text

    def _fetch(self, session_id: str) -> SessionRecord:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM sessions WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (session_id, self._ctx.tenant_id, self._ctx.user_id),
        ).fetchone()
        if row is None:
            raise SessionNotFound("会话不存在")
        return _session_record(row)

    def create(self, title: str = DEFAULT_SESSION_TITLE) -> SessionRecord:
        clean_title = self._clean_title(title)
        session_id = "S-" + uuid.uuid4().hex[:12].upper()
        now = self._now()
        self._conn.execute(
            "INSERT INTO sessions(session_id, tenant_id, user_id, title, pinned, archived, created_at, last_message_at) "
            "VALUES (?, ?, ?, ?, 0, 0, ?, ?)",
            (session_id, self._ctx.tenant_id, self._ctx.user_id, clean_title, now, now),
        )
        return self._fetch(session_id)

    def list(self, *, include_archived: bool = False) -> list[SessionRecord]:
        clauses = ["tenant_id = ?", "user_id = ?"]
        params: list[Any] = [self._ctx.tenant_id, self._ctx.user_id]
        if not include_archived:
            clauses.append("archived = 0")
        where = " AND ".join(clauses)
        rows = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM sessions WHERE {where} "
            "ORDER BY pinned DESC, last_message_at DESC, session_id ASC",
            params,
        ).fetchall()
        return [_session_record(row) for row in rows]

    def get(self, session_id: str) -> SessionRecord:
        return self._fetch(session_id)

    def rename(self, session_id: str, title: str) -> SessionRecord:
        clean_title = self._clean_title(title)
        cursor = self._conn.execute(
            "UPDATE sessions SET title = ? WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (clean_title, session_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        if cursor.rowcount == 0:
            raise SessionNotFound("会话不存在")
        return self._fetch(session_id)

    def set_pinned(self, session_id: str, pinned: bool = True) -> SessionRecord:
        cursor = self._conn.execute(
            "UPDATE sessions SET pinned = ? WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (1 if pinned else 0, session_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        if cursor.rowcount == 0:
            raise SessionNotFound("会话不存在")
        return self._fetch(session_id)

    def _set_archived(self, session_id: str, archived: bool) -> SessionRecord:
        cursor = self._conn.execute(
            "UPDATE sessions SET archived = ? WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (1 if archived else 0, session_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        if cursor.rowcount == 0:
            raise SessionNotFound("会话不存在")
        return self._fetch(session_id)

    def archive(self, session_id: str) -> SessionRecord:
        return self._set_archived(session_id, True)

    def unarchive(self, session_id: str) -> SessionRecord:
        return self._set_archived(session_id, False)

    def delete(self, session_id: str) -> None:
        self._fetch(session_id)  # 跨租户/未知会话先拒绝
        # 显式级联（不依赖 PRAGMA foreign_keys 是否开启）：先删依赖 messages 的 tool_calls，
        # 再删 messages；proposals 在迁移里没有 ON DELETE CASCADE，也必须先清理。
        self._conn.execute("DELETE FROM tool_calls WHERE session_id = ?", (session_id,))
        self._conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        self._conn.execute(
            "DELETE FROM proposals WHERE session_id = ? AND tenant_id = ?",
            (session_id, self._ctx.tenant_id),
        )
        cursor = self._conn.execute(
            "DELETE FROM sessions WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (session_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        if cursor.rowcount == 0:
            raise SessionNotFound("会话不存在")

    def append_message(self, session_id: str, role: str, content: str) -> MessageRecord:
        self._fetch(session_id)  # 跨租户/未知会话先拒绝
        if role not in MESSAGE_ROLES:
            raise SessionValidationError("role 只能是 user/assistant/tool/system")
        if not isinstance(content, str):
            raise SessionValidationError("消息内容必须是字符串")
        now = self._now()
        cursor = self._conn.execute(
            "INSERT INTO messages(session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, role, content, now),
        )
        message_id = cursor.lastrowid
        if message_id is None:
            raise sqlite3.DatabaseError("inserted message has no id")
        updated = self._conn.execute(
            "UPDATE sessions SET last_message_at = ? WHERE session_id = ? AND tenant_id = ? AND user_id = ?",
            (now, session_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        if updated.rowcount == 0:
            raise SessionNotFound("会话不存在")
        return MessageRecord(
            message_id=int(message_id),
            session_id=session_id,
            role=role,
            content=content,
            created_at=now,
        )

    def list_messages(self, session_id: str, limit: int | None = None) -> list[MessageRecord]:
        self._fetch(session_id)  # 跨租户/未知会话先拒绝
        where = "m.session_id = ? AND s.tenant_id = ? AND s.user_id = ?"
        params: list[Any] = [session_id, self._ctx.tenant_id, self._ctx.user_id]
        if limit is None:
            rows = self._conn.execute(
                f"SELECT {self.JOINT_MESSAGE_COLUMNS} FROM messages m "
                f"JOIN sessions s ON s.session_id = m.session_id WHERE {where} "
                "ORDER BY m.created_at ASC, m.message_id ASC",
                params,
            ).fetchall()
            return [_message_record(row) for row in rows]
        size = max(1, min(int(limit), MAX_MESSAGE_LIMIT))
        rows = self._conn.execute(
            f"SELECT {self.JOINT_MESSAGE_COLUMNS} FROM messages m "
            f"JOIN sessions s ON s.session_id = m.session_id WHERE {where} "
            "ORDER BY m.created_at DESC, m.message_id DESC LIMIT ?",
            [*params, size],
        ).fetchall()
        return [_message_record(row) for row in reversed(rows)]
