from __future__ import annotations

import sqlite3

import pytest

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TaskNotFound, TenantTaskRepository
from runtime.reminder_scheduler import ReminderScheduler
from services.notification_service import NotificationNotFound, NotificationService
from services.reminder_service import ReminderNotFound, ReminderService, ReminderValidationError


@pytest.fixture()
def reminder_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-REMIND")
    return db_path


def _legacy_context(conn: sqlite3.Connection) -> TenantContext:
    row = conn.execute("SELECT user_id, tenant_id FROM users ORDER BY user_id ASC LIMIT 1").fetchone()
    assert row is not None
    return TenantContext(row["tenant_id"], row["user_id"])


def _register(conn: sqlite3.Connection, invite_code: str, username: str):
    return AuthService(conn).register(invite_code, username, "password123")


def test_v2_reminder_migration_tables_and_constraints(reminder_db):
    """v2 迁移必须提供 reminders / notifications 表及关键约束（唯一、外键、状态 CHECK）。"""
    conn = connect(reminder_db)
    try:
        versions = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        assert {"0001_v2_auth_tenant", "0002_v2_task_archive", "0003_v2_tenant_task_dedupe"} <= versions
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"reminders", "notifications"} <= tables

        ctx = _legacy_context(conn)
        task = TenantTaskRepository(conn, ctx).create(
            title="提醒迁移测试任务", course="测试课程", due_at="2026-12-30"
        )
        conn.execute(
            "INSERT INTO reminders(tenant_id, task_id, remind_at) VALUES (?, ?, ?)",
            (ctx.tenant_id, task.task_id, "2026-12-30T09:00:00Z"),
        )
        reminder_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # 状态 CHECK：非法状态写入必须被数据库拒绝
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE reminders SET status='bogus' WHERE reminder_id=?", (reminder_id,))
        # 任务外键：不存在的 task_id 必须被拒绝
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO reminders(tenant_id, task_id, remind_at) VALUES (?, 999999, ?)",
                (ctx.tenant_id, "2026-12-31T09:00:00Z"),
            )
        # UNIQUE(reminder_id, user_id)：同一提醒对同一用户只能有一条通知
        conn.execute(
            "INSERT INTO notifications(tenant_id, user_id, reminder_id, title) VALUES (?, ?, ?, '第一条')",
            (ctx.tenant_id, ctx.user_id, reminder_id),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO notifications(tenant_id, user_id, reminder_id, title) VALUES (?, ?, ?, '重复')",
                (ctx.tenant_id, ctx.user_id, reminder_id),
            )
    finally:
        conn.close()


def test_scan_due_creates_one_notification_and_is_idempotent(reminder_db):
    """到期提醒扫描一次只产生一条通知；重复扫描不重复通知；未到期提醒不动。"""
    conn = connect(reminder_db)
    try:
        alice = _register(conn, "INV-REMIND", "alice")
        ctx = TenantContext(alice.tenant_id, alice.user_id)
        repo = TenantTaskRepository(conn, ctx)
        task = repo.create(title="数据库作业", course="数据库", due_at="2026-12-20", priority="high")
        service = ReminderService(conn, ctx)
        due = service.create_for_task(task.task_id, "2026-12-13T00:00:00Z")
        future = service.create_for_task(task.task_id, "2026-12-31T00:00:00Z")
        assert [item.reminder_id for item in service.list()] == [due.reminder_id, future.reminder_id]
        assert service.list(task_id=task.task_id) == service.list()
        assert due.status == "pending"

        notifications = NotificationService(conn, ctx)
        scheduler = ReminderScheduler(conn, notifications)
        first = scheduler.scan_due("2026-12-13T12:00:00Z")
        assert first["notified"] == [due.reminder_id]
        assert first["cancelled"] == []
        assert notifications.unread_count() == 1
        unread = notifications.list_unread()
        assert len(unread) == 1 and unread[0].reminder_id == due.reminder_id
        assert "数据库作业" in unread[0].title and "数据库" in unread[0].body
        assert unread[0].tenant_id == ctx.tenant_id and unread[0].user_id == ctx.user_id
        statuses = {item.reminder_id: item.status for item in service.list()}
        assert statuses[due.reminder_id] == "sent"
        assert statuses[future.reminder_id] == "pending"

        # 第二次扫描：幂等，不再新增通知
        second = scheduler.scan_due("2026-12-13T12:00:01Z")
        assert second["notified"] == []
        assert notifications.unread_count() == 1
        assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM reminders WHERE status='sent'").fetchone()[0] == 1

        # 未到期提醒即使重复扫描也不发；到期后才发送
        assert scheduler.scan_due("2026-12-30T23:59:59Z")["notified"] == []
        assert scheduler.scan_due("2026-12-31T00:00:00Z")["notified"] == [future.reminder_id]
        assert notifications.unread_count() == 2
    finally:
        conn.close()


def test_done_and_archived_tasks_cancel_reminders(reminder_db):
    """已完成 / 已归档任务的提醒在扫描时被取消且不产生通知；手动取消幂等；已发送不可取消。"""
    conn = connect(reminder_db)
    try:
        alice = _register(conn, "INV-REMIND", "alice")
        ctx = TenantContext(alice.tenant_id, alice.user_id)
        repo = TenantTaskRepository(conn, ctx)
        done_task = repo.create(title="已完成作业", course="数据库", due_at="2026-12-20")
        archived_task = repo.create(title="归档作业", course="计算机网络", due_at="2026-12-21")
        live_task = repo.create(title="进行中作业", course="软件工程", due_at="2026-12-22")
        cancelled_task = repo.create(title="手动取消作业", course="操作系统", due_at="2026-12-23")

        service = ReminderService(conn, ctx)
        r_done = service.create_for_task(done_task.task_id, "2026-12-13T00:00:00Z")
        r_archived = service.create_for_task(archived_task.task_id, "2026-12-13T00:00:00Z")
        r_live = service.create_for_task(live_task.task_id, "2026-12-13T00:00:00Z")
        r_cancelled = service.create_for_task(cancelled_task.task_id, "2026-12-13T00:00:00Z")
        repo.complete(done_task.task_id)
        repo.archive(archived_task.task_id)
        assert service.cancel(r_cancelled.reminder_id).status == "cancelled"
        assert service.cancel(r_cancelled.reminder_id).status == "cancelled"  # 幂等
        assert [item.reminder_id for item in service.list(task_id=done_task.task_id)] == [r_done.reminder_id]

        notifications = NotificationService(conn, ctx)
        result = ReminderScheduler(conn, notifications).scan_due("2026-12-13T12:00:00Z")
        assert result["notified"] == [r_live.reminder_id]
        assert set(result["cancelled"]) == {r_done.reminder_id, r_archived.reminder_id}
        statuses = {item.reminder_id: item.status for item in service.list()}
        assert statuses[r_done.reminder_id] == "cancelled"
        assert statuses[r_archived.reminder_id] == "cancelled"
        assert statuses[r_live.reminder_id] == "sent"
        assert statuses[r_cancelled.reminder_id] == "cancelled"
        assert notifications.unread_count() == 1
        assert [item.reminder_id for item in notifications.list_unread()] == [r_live.reminder_id]

        # 已取消的提醒不能再延后；非法分钟数被拒绝；已发送提醒可取消（关闭后续通知）
        with pytest.raises(ReminderValidationError):
            service.snooze(r_cancelled.reminder_id, 10)
        with pytest.raises(ReminderValidationError):
            service.snooze(r_cancelled.reminder_id, 0)
        assert service.cancel(r_live.reminder_id).status == "cancelled"
        assert service.cancel(r_live.reminder_id).status == "cancelled"  # 幂等
    finally:
        conn.close()


def test_snooze_mark_read_and_cross_tenant_isolation(reminder_db):
    """稍后提醒（含已发送通知再次延后）、已读标记幂等，以及提醒/通知跨租户隔离。"""
    conn = connect(reminder_db)
    try:
        auth = AuthService(conn)
        alice = auth.register("INV-REMIND", "alice", "password123")
        bob = auth.register(auth.create_invite(max_uses=1), "bob", "password123")
        alice_ctx = TenantContext(alice.tenant_id, alice.user_id)
        bob_ctx = TenantContext(bob.tenant_id, bob.user_id)
        task = TenantTaskRepository(conn, alice_ctx).create(
            title="软件工程大作业", course="软件工程", due_at="2026-12-25"
        )

        service = ReminderService(conn, alice_ctx)
        due = service.create_for_task(task.task_id, "2026-12-13T00:00:00Z")
        later = service.create_for_task(task.task_id, "2026-12-14T00:00:00Z")
        snoozed = service.snooze(later.reminder_id, 60, now_iso="2026-12-13T10:00:00Z")
        assert snoozed.status == "snoozed"
        assert snoozed.snoozed_until == "2026-12-13T11:00:00Z"

        notifications = NotificationService(conn, alice_ctx)
        scheduler = ReminderScheduler(conn, notifications)
        first = scheduler.scan_due("2026-12-13T10:30:00Z")
        assert first["notified"] == [due.reminder_id]  # 延后的提醒未到 snoozed_until，不发送
        assert notifications.unread_count() == 1
        notification = notifications.list_unread()[0]
        assert notification.tenant_id == alice.tenant_id and notification.user_id == alice.user_id

        read = notifications.mark_read(notification.notification_id)
        assert read.read_at is not None
        assert notifications.unread_count() == 0 and notifications.list_unread() == []
        assert [item.notification_id for item in notifications.list_all()] == [notification.notification_id]
        assert notifications.mark_read(notification.notification_id).read_at == read.read_at  # 幂等

        # “稍后提醒”：对已到达的提醒再延后，旧通知被移除，到点后重新通知
        again = service.snooze(due.reminder_id, 15, now_iso="2026-12-13T10:30:00Z")
        assert again.status == "snoozed" and again.snoozed_until == "2026-12-13T10:45:00Z"
        assert notifications.list_all() == []
        assert scheduler.scan_due("2026-12-13T10:40:00Z")["notified"] == []
        assert scheduler.scan_due("2026-12-13T10:50:00Z")["notified"] == [due.reminder_id]
        assert notifications.unread_count() == 1
        reissued = notifications.list_unread()[0]
        assert reissued.reminder_id == due.reminder_id

        second = scheduler.scan_due("2026-12-13T11:30:00Z")
        assert second["notified"] == [later.reminder_id]
        assert notifications.unread_count() == 2

        # 跨租户隔离：Bob 看不到也改不了 Alice 的提醒 / 通知 / 任务
        bob_service = ReminderService(conn, bob_ctx)
        bob_notifications = NotificationService(conn, bob_ctx)
        assert bob_service.list() == []
        assert bob_notifications.list_unread() == [] and bob_notifications.unread_count() == 0
        with pytest.raises(ReminderNotFound):
            bob_service.snooze(due.reminder_id, 30)
        with pytest.raises(ReminderNotFound):
            bob_service.cancel(due.reminder_id)
        with pytest.raises(ReminderNotFound):
            bob_service.get(due.reminder_id)
        with pytest.raises(NotificationNotFound):
            bob_notifications.mark_read(reissued.notification_id)
        with pytest.raises(TaskNotFound):
            bob_service.create_for_task(task.task_id, "2026-12-13T00:00:00Z")
        assert len(service.list()) == 2
    finally:
        conn.close()