from __future__ import annotations

import sqlite3
import threading
from typing import Any

from services.notification_service import NotificationService
from services.reminder_service import now_utc_iso, to_utc_iso


class ReminderScheduler:
    """站内提醒调度器：扫描到期提醒、跳过无效任务、生成站内通知。

    - 不依赖 APScheduler；scan_due(now_iso) 由调用方显式触发，方便测试
      与将来接入后台调度循环（见 ReminderSchedulerLoop）。
    - 幂等：notifications 表 UNIQUE(reminder_id, user_id) + INSERT OR IGNORE，
      重复扫描不会重复通知；提醒只会从 pending/snoozed 变为 sent/cancelled。
    - 已完成 / 已归档任务的提醒会在扫描时被取消，即使尚未到期。
    """

    def __init__(self, conn: sqlite3.Connection, notifications: NotificationService) -> None:
        self._conn = conn
        self._notifications = notifications

    # ---------------------------------------------------------------- 内部工具
    def _cancel_reminder(self, reminder_id: int, tenant_id: int) -> None:
        self._conn.execute(
            "UPDATE reminders SET status = 'cancelled' "
            "WHERE reminder_id = ? AND tenant_id = ? AND status IN ('pending', 'snoozed')",
            (reminder_id, tenant_id),
        )

    def _mark_sent(self, reminder_id: int, tenant_id: int) -> None:
        self._conn.execute(
            "UPDATE reminders SET status = 'sent' "
            "WHERE reminder_id = ? AND tenant_id = ? AND status IN ('pending', 'snoozed')",
            (reminder_id, tenant_id),
        )

    def _cancel_for_closed_tasks(self) -> list[int]:
        """取消已完成 / 已归档任务名下所有未发送提醒（与是否到期无关）。"""
        rows = self._conn.execute(
            "SELECT r.reminder_id, r.tenant_id FROM reminders r "
            "JOIN tasks t ON t.task_id = r.task_id "
            "WHERE r.status IN ('pending', 'snoozed') "
            "AND t.tenant_id = r.tenant_id "
            "AND (t.status = 'done' OR t.archived_at IS NOT NULL) "
            "ORDER BY r.reminder_id ASC"
        ).fetchall()
        cancelled: list[int] = []
        for row in rows:
            self._cancel_reminder(row["reminder_id"], row["tenant_id"])
            cancelled.append(int(row["reminder_id"]))
        return cancelled

    def _notification_user(self, tenant_id: int, created_by: int | None) -> int | None:
        """通知接收人：优先任务创建者，否则用该租户第一个用户兜底。"""
        if created_by is not None:
            row = self._conn.execute(
                "SELECT user_id FROM users WHERE user_id = ? AND tenant_id = ?",
                (created_by, tenant_id),
            ).fetchone()
            if row is not None:
                return int(row["user_id"])
        row = self._conn.execute(
            "SELECT user_id FROM users WHERE tenant_id = ? ORDER BY user_id ASC LIMIT 1",
            (tenant_id,),
        ).fetchone()
        return int(row["user_id"]) if row is not None else None

    def _due_reminders(self, now_iso: str) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT r.reminder_id, r.tenant_id, r.task_id, r.remind_at, r.status, r.snoozed_until, "
            "       t.tenant_id AS task_tenant_id, t.status AS task_status, t.archived_at, "
            "       t.title AS task_title, t.course AS task_course, t.due_at AS task_due_at, "
            "       t.created_by AS task_created_by "
            "FROM reminders r JOIN tasks t ON t.task_id = r.task_id "
            "WHERE (r.status = 'pending' AND r.remind_at <= ?) "
            "   OR (r.status = 'snoozed' AND r.snoozed_until IS NOT NULL AND r.snoozed_until <= ?) "
            "ORDER BY r.remind_at ASC, r.reminder_id ASC",
            (now_iso, now_iso),
        ).fetchall()

    # ---------------------------------------------------------------- 对外接口
    def scan_due(self, now_iso: str | None = None) -> dict[str, Any]:
        """扫描一次到期提醒并生成站内通知。

        返回 {"now", "notified": [reminder_id], "cancelled": [reminder_id],
        "skipped": [reminder_id], "notified_count", "cancelled_count"}。
        """
        now = to_utc_iso(now_iso) if now_iso else now_utc_iso()
        cancelled = self._cancel_for_closed_tasks()
        notified: list[int] = []
        skipped: list[int] = []
        for row in self._due_reminders(now):
            reminder_id = int(row["reminder_id"])
            tenant_id = int(row["tenant_id"])
            if int(row["task_tenant_id"]) != tenant_id:
                # 数据异常（任务不属于提醒所在租户）：不发通知，交给人工排查
                skipped.append(reminder_id)
                continue
            if row["task_status"] == "done" or row["archived_at"] is not None:
                self._cancel_reminder(reminder_id, tenant_id)
                cancelled.append(reminder_id)
                continue
            user_id = self._notification_user(tenant_id, row["task_created_by"])
            if user_id is None:
                skipped.append(reminder_id)
                continue
            title = f"任务提醒：{row['task_title']}"
            body = f"课程：{row['task_course']}；截止日期：{row['task_due_at']}"
            self._notifications.create_for(
                tenant_id,
                user_id,
                reminder_id=reminder_id,
                title=title,
                body=body,
            )
            self._mark_sent(reminder_id, tenant_id)
            notified.append(reminder_id)
        return {
            "now": now,
            "notified": notified,
            "cancelled": cancelled,
            "skipped": skipped,
            "notified_count": len(notified),
            "cancelled_count": len(cancelled),
        }


class ReminderSchedulerLoop:
    """可选的后台轮询器（仅标准库 threading，无 APScheduler 依赖）。

    业务代码与测试永远直接调用 ReminderScheduler.scan_due；该类只负责按固定
    间隔触发扫描，异常记录在 last_error 而不终止线程。若未来引入 APScheduler，
    可把 scan_due 注册为定时任务替换本类。
    """

    def __init__(self, scheduler: ReminderScheduler, *, interval_seconds: float = 60.0) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds 必须为正数")
        self._scheduler = scheduler
        self._interval = float(interval_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_error: Exception | None = None
        self.scan_count = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def run_once(self) -> dict[str, Any]:
        result = self._scheduler.scan_due()
        self.scan_count += 1
        return result

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:  # 后台线程允许失败一次后继续
                self.last_error = exc
            if self._stop.wait(self._interval):
                return

    def start(self) -> "ReminderSchedulerLoop":
        if self.running:
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="reminder-scheduler-loop", daemon=True)
        self._thread.start()
        return self

    def stop(self, *, timeout: float = 5.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
        self._thread = None


__all__ = ["ReminderScheduler", "ReminderSchedulerLoop"]