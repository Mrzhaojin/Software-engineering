from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from auth.context import TenantContext
from services.reminder_service import now_utc_iso


class NotificationError(Exception):
    """通知领域错误；code 供工具层 / 前端映射。"""

    code = "NOTIFICATION_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotificationNotFound(NotificationError):
    code = "NOTIFICATION_NOT_FOUND"


@dataclass(frozen=True)
class NotificationRecord:
    notification_id: int
    tenant_id: int
    user_id: int
    reminder_id: int | None
    title: str
    body: str
    read_at: str | None
    created_at: str


def _to_record(row: sqlite3.Row) -> NotificationRecord:
    return NotificationRecord(
        notification_id=row["notification_id"],
        tenant_id=row["tenant_id"],
        user_id=row["user_id"],
        reminder_id=row["reminder_id"],
        title=row["title"],
        body=row["body"],
        read_at=row["read_at"],
        created_at=row["created_at"],
    )


class NotificationService:
    """站内通知：按 tenant_id + user_id 隔离的未读列表 / 已读标记 / 未读数。

    create / create_for 供提醒调度器写入通知；UNIQUE(reminder_id, user_id)
    + INSERT OR IGNORE 保证同一条提醒对同一用户最多一条通知，可安全重扫。
    """

    COLUMNS = (
        "notification_id, tenant_id, user_id, reminder_id, title, body, read_at, created_at"
    )

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._conn = conn
        self._ctx = context

    def _fetch(self, notification_id: int) -> NotificationRecord:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM notifications "
            "WHERE notification_id = ? AND tenant_id = ? AND user_id = ?",
            (notification_id, self._ctx.tenant_id, self._ctx.user_id),
        ).fetchone()
        if row is None:
            raise NotificationNotFound("通知不存在")
        return _to_record(row)

    def create(self, reminder_id: int | None, title: str, body: str = "") -> NotificationRecord | None:
        """为当前上下文用户创建通知；重复（同提醒同用户）时返回 None。"""
        return self.create_for(
            self._ctx.tenant_id,
            self._ctx.user_id,
            reminder_id=reminder_id,
            title=title,
            body=body,
        )

    def create_for(
        self,
        tenant_id: int,
        user_id: int,
        *,
        reminder_id: int | None = None,
        title: str,
        body: str = "",
    ) -> NotificationRecord | None:
        """系统级写入入口（调度器使用）：显式指定 tenant/user，重复通知被忽略。"""
        cursor = self._conn.execute(
            "INSERT OR IGNORE INTO notifications(tenant_id, user_id, reminder_id, title, body) "
            "VALUES (?, ?, ?, ?, ?)",
            (tenant_id, user_id, reminder_id, str(title), str(body or "")),
        )
        if cursor.rowcount == 0:
            return None
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM notifications WHERE notification_id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return _to_record(row) if row is not None else None

    def list_unread(self) -> list[NotificationRecord]:
        rows = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM notifications "
            "WHERE tenant_id = ? AND user_id = ? AND read_at IS NULL "
            "ORDER BY created_at DESC, notification_id DESC",
            (self._ctx.tenant_id, self._ctx.user_id),
        ).fetchall()
        return [_to_record(row) for row in rows]

    def list_all(self, limit: int = 50) -> list[NotificationRecord]:
        """当前用户通知（含已读），按时间倒序；供通知中心历史列表使用。"""
        limit = max(1, min(int(limit), 500))
        rows = self._conn.execute(
            f"SELECT {self.COLUMNS} FROM notifications "
            "WHERE tenant_id = ? AND user_id = ? "
            "ORDER BY created_at DESC, notification_id DESC LIMIT ?",
            (self._ctx.tenant_id, self._ctx.user_id, limit),
        ).fetchall()
        return [_to_record(row) for row in rows]

    def unread_count(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total FROM notifications "
            "WHERE tenant_id = ? AND user_id = ? AND read_at IS NULL",
            (self._ctx.tenant_id, self._ctx.user_id),
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def mark_read(self, notification_id: int) -> NotificationRecord:
        """标记单条通知已读；重复标记幂等，跨租户/跨用户一律 NotificationNotFound。"""
        try:
            notification_id = int(notification_id)
        except (TypeError, ValueError):
            raise NotificationNotFound("通知不存在") from None
        record = self._fetch(notification_id)
        if record.read_at is not None:
            return record
        self._conn.execute(
            "UPDATE notifications SET read_at = ? "
            "WHERE notification_id = ? AND tenant_id = ? AND user_id = ? AND read_at IS NULL",
            (now_utc_iso(), notification_id, self._ctx.tenant_id, self._ctx.user_id),
        )
        return self._fetch(notification_id)


__all__ = [
    "NotificationError",
    "NotificationNotFound",
    "NotificationRecord",
    "NotificationService",
]