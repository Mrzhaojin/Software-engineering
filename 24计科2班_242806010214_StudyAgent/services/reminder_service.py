from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from auth.context import TenantContext
from db.v2_repositories import TaskNotFound

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

STATUS_PENDING = "pending"
STATUS_SENT = "sent"
STATUS_CANCELLED = "cancelled"
STATUS_SNOOZED = "snoozed"
ACTIVE_STATUSES = (STATUS_PENDING, STATUS_SNOOZED)


class ReminderError(Exception):
    """提醒领域错误；code 供工具层 / 前端映射。"""

    code = "REMINDER_ERROR"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class ReminderNotFound(ReminderError):
    code = "REMINDER_NOT_FOUND"


class ReminderValidationError(ReminderError):
    code = "INVALID_REMINDER"


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime(UTC_FORMAT)


def to_utc_iso(value: str | datetime) -> str:
    """把 ISO 8601 时间规范化为 UTC 的 YYYY-MM-DDTHH:MM:SSZ。

    统一格式后 remind_at / snoozed_until 可直接按字符串比较和排序；
    仅日期（如 2026-12-20）按当天 00:00:00 UTC 处理，方便与 tasks.due_at 对齐。
    """
    if isinstance(value, datetime):
        parsed = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).strftime(UTC_FORMAT)
    text = (value or "").strip()
    if not text:
        raise ReminderValidationError("时间不能为空，需为 ISO 8601 格式，如 2026-12-20T09:00:00Z")
    candidate = text[:-1] + "+00:00" if text[-1] in ("Z", "z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise ReminderValidationError(
            f"无法解析时间：{text}，需为 ISO 8601 格式，如 2026-12-20T09:00:00Z"
        ) from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime(UTC_FORMAT)


def add_minutes(iso_text: str, minutes: int) -> str:
    """在已规范化的 UTC 时间上加分钟数，返回同样格式。"""
    shifted = datetime.strptime(iso_text, UTC_FORMAT) + timedelta(minutes=minutes)
    return shifted.strftime(UTC_FORMAT)


@dataclass(frozen=True)
class ReminderRecord:
    reminder_id: int
    task_id: int
    remind_at: str
    status: str
    snoozed_until: str | None
    created_at: str
    task_title: str = ""
    task_course: str = ""


def _to_record(row: sqlite3.Row) -> ReminderRecord:
    return ReminderRecord(
        reminder_id=row["reminder_id"],
        task_id=row["task_id"],
        remind_at=row["remind_at"],
        status=row["status"],
        snoozed_until=row["snoozed_until"],
        created_at=row["created_at"],
        task_title=row["task_title"] or "",
        task_course=row["task_course"] or "",
    )


class ReminderService:
    """任务提醒的租户内应用服务：创建 / 查询 / 延后 / 取消。

    所有 SQL 都带 tenant_id，跨租户访问一律 ReminderNotFound；
    时间统一存 UTC 的 YYYY-MM-DDTHH:MM:SSZ，便于字符串比较与扫描。
    """

    COLUMNS = (
        "r.reminder_id, r.task_id, r.remind_at, r.status, r.snoozed_until, r.created_at, "
        "t.title AS task_title, t.course AS task_course"
    )
    FROM_TASKS = "FROM reminders r LEFT JOIN tasks t ON t.task_id = r.task_id AND t.tenant_id = r.tenant_id"

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._conn = conn
        self._ctx = context

    @staticmethod
    def _positive_int(value: object, name: str) -> int:
        try:
            result = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ReminderValidationError(f"{name} 必须是整数") from None
        if result <= 0:
            raise ReminderValidationError(f"{name} 必须为正整数")
        return result

    def _fetch(self, reminder_id: int) -> ReminderRecord:
        row = self._conn.execute(
            f"SELECT {self.COLUMNS} {self.FROM_TASKS} "
            "WHERE r.reminder_id = ? AND r.tenant_id = ?",
            (reminder_id, self._ctx.tenant_id),
        ).fetchone()
        if row is None:
            raise ReminderNotFound("提醒不存在")
        return _to_record(row)

    def _require_task(self, task_id: int) -> sqlite3.Row:
        row = self._conn.execute(
            "SELECT task_id, title, course, status, archived_at, created_by "
            "FROM tasks WHERE task_id = ? AND tenant_id = ?",
            (task_id, self._ctx.tenant_id),
        ).fetchone()
        if row is None:
            raise TaskNotFound("任务不存在")
        return row

    def get(self, reminder_id: int) -> ReminderRecord:
        return self._fetch(self._positive_int(reminder_id, "reminder_id"))

    def create_for_task(self, task_id: int, remind_at: str) -> ReminderRecord:
        """为当前租户下的任务创建 pending 提醒；任务不属于本租户时抛 TaskNotFound。"""
        task_id = self._positive_int(task_id, "task_id")
        remind_at = to_utc_iso(remind_at)
        self._require_task(task_id)
        cursor = self._conn.execute(
            "INSERT INTO reminders(tenant_id, task_id, remind_at, status) VALUES (?, ?, ?, 'pending')",
            (self._ctx.tenant_id, task_id, remind_at),
        )
        reminder_id = cursor.lastrowid
        if reminder_id is None:
            raise sqlite3.DatabaseError("inserted reminder has no id")
        return self._fetch(reminder_id)

    def list(self, task_id: int | None = None) -> list[ReminderRecord]:
        """列出当前租户的提醒；给 task_id 时只看该任务。"""
        clauses = ["r.tenant_id = ?"]
        params: list[object] = [self._ctx.tenant_id]
        if task_id is not None:
            clauses.append("r.task_id = ?")
            params.append(self._positive_int(task_id, "task_id"))
        rows = self._conn.execute(
            f"SELECT {self.COLUMNS} {self.FROM_TASKS} "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY r.remind_at ASC, r.reminder_id ASC",
            params,
        ).fetchall()
        return [_to_record(row) for row in rows]

    def snooze(self, reminder_id: int, minutes: int, *, now_iso: str | None = None) -> ReminderRecord:
        """把提醒延后 minutes 分钟：状态置 snoozed 并记录 snoozed_until。

        snoozed_until 从“现在”（或显式 now_iso，便于测试）起算；
        ReminderScheduler.scan_due 会在 snoozed_until 到点后重新生成通知。
        已发送的提醒也可延后（对应“稍后提醒”）：先移除当前站内通知，
        否则 notifications 的 UNIQUE(reminder_id, user_id) 会阻止再次通知。
        """
        reminder_id = self._positive_int(reminder_id, "reminder_id")
        minutes = self._positive_int(minutes, "minutes")
        record = self._fetch(reminder_id)
        if record.status == STATUS_CANCELLED:
            raise ReminderValidationError("已取消的提醒不能延后", "REMINDER_CANCELLED")
        base = to_utc_iso(now_iso) if now_iso else now_utc_iso()
        if record.status == STATUS_SENT:
            self._conn.execute(
                "DELETE FROM notifications WHERE tenant_id = ? AND user_id = ? AND reminder_id = ?",
                (self._ctx.tenant_id, self._ctx.user_id, reminder_id),
            )
        self._conn.execute(
            "UPDATE reminders SET status = 'snoozed', snoozed_until = ? "
            "WHERE reminder_id = ? AND tenant_id = ? AND status <> 'cancelled'",
            (add_minutes(base, minutes), reminder_id, self._ctx.tenant_id),
        )
        return self._fetch(reminder_id)

    def cancel(self, reminder_id: int) -> ReminderRecord:
        """取消提醒；对已取消提醒幂等；已发送的提醒也可取消（关闭后续通知）。"""
        reminder_id = self._positive_int(reminder_id, "reminder_id")
        record = self._fetch(reminder_id)
        if record.status == STATUS_CANCELLED:
            return record
        self._conn.execute(
            "UPDATE reminders SET status = 'cancelled' "
            "WHERE reminder_id = ? AND tenant_id = ? AND status <> 'cancelled'",
            (reminder_id, self._ctx.tenant_id),
        )
        return self._fetch(reminder_id)


__all__ = [
    "ACTIVE_STATUSES",
    "STATUS_CANCELLED",
    "STATUS_PENDING",
    "STATUS_SENT",
    "STATUS_SNOOZED",
    "ReminderError",
    "ReminderNotFound",
    "ReminderRecord",
    "ReminderService",
    "ReminderValidationError",
    "add_minutes",
    "now_utc_iso",
    "to_utc_iso",
]