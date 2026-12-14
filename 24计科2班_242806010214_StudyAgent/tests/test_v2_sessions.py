from __future__ import annotations

import pytest

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from db.session_repository import SessionNotFound, SessionRepository, SessionValidationError
from services.session_service import SessionService


@pytest.fixture()
def session_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-SESSION")
    return db_path


def _open_identity(db_path, username):
    """注册一个独立租户/用户（走真实 AuthService），返回该用户的连接与上下文。"""
    conn = connect(db_path)
    auth = AuthService(conn)
    invite = auth.create_invite(max_uses=1)
    identity = auth.register(invite, username, "password123")
    return conn, TenantContext(identity.tenant_id, identity.user_id)


def test_session_lifecycle_list_rename_pin_archive_and_delete(session_db):
    conn, ctx = _open_identity(session_db, "alice")
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"sessions", "messages"} <= tables  # v2 迁移已建表

        repo = SessionRepository(conn, ctx)
        first = repo.create("高数复习")
        second = repo.create("英语作文")
        assert first.title == "高数复习"
        assert first.pinned is False and first.archived is False
        assert first.created_at == first.last_message_at
        assert first.created_at.endswith("Z") and len(first.created_at) == 20
        assert {s.session_id for s in repo.list()} == {first.session_id, second.session_id}

        # 重命名 + 置顶：置顶会话稳定排在最前
        renamed = repo.rename(first.session_id, "高数期末复习")
        assert renamed.title == "高数期末复习"
        pinned = repo.set_pinned(first.session_id)
        assert pinned.pinned is True
        assert repo.list()[0].session_id == first.session_id

        # 归档后默认列表隐藏，include_archived 可见，可再取消归档
        assert repo.archive(second.session_id).archived is True
        assert [s.session_id for s in repo.list()] == [first.session_id]
        assert {s.session_id for s in repo.list(include_archived=True)} == {first.session_id, second.session_id}
        assert repo.unarchive(second.session_id).archived is False
        assert {s.session_id for s in repo.list()} == {first.session_id, second.session_id}

        # 消息落库；删除会话时级联删除消息与工具轨迹
        repo.append_message(first.session_id, "user", "矩阵怎么求逆？")
        assistant_message = repo.append_message(first.session_id, "assistant", "用高斯-约当消元。")
        conn.execute(
            "INSERT INTO tool_calls(session_id, message_id, name, arguments_json, result_json, status) "
            "VALUES (?, ?, 'get_task_detail', '{}', '{}', 'ok')",
            (first.session_id, assistant_message.message_id),
        )
        assert conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (first.session_id,)
        ).fetchone()[0] == 2
        assert conn.execute(
            "SELECT COUNT(*) FROM tool_calls WHERE session_id = ?", (first.session_id,)
        ).fetchone()[0] == 1
        repo.delete(first.session_id)
        assert conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ?", (first.session_id,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM tool_calls WHERE session_id = ?", (first.session_id,)
        ).fetchone()[0] == 0
        with pytest.raises(SessionNotFound):
            repo.get(first.session_id)
        with pytest.raises(SessionNotFound):
            repo.rename(first.session_id, "已删除")
        with pytest.raises(SessionValidationError):
            repo.create("   ")
        with pytest.raises(SessionValidationError):
            repo.append_message(second.session_id, "robot", "非法角色")
    finally:
        conn.close()


def test_cross_tenant_sessions_and_messages_are_isolated(session_db):
    alice_conn, alice_ctx = _open_identity(session_db, "alice")
    bob_conn, bob_ctx = _open_identity(session_db, "bob")
    try:
        alice_repo = SessionRepository(alice_conn, alice_ctx)
        bob_repo = SessionRepository(bob_conn, bob_ctx)
        alice_service = SessionService(alice_conn, alice_ctx)
        bob_service = SessionService(bob_conn, bob_ctx)
        session_id = alice_service.create_session("alice 私有会话")["session_id"]
        alice_service.append_exchange(session_id, "今天学什么？", "复习数据库范式。")

        assert bob_repo.list() == []
        assert bob_service.list_sessions() == []
        cross_tenant_calls = [
            lambda: bob_repo.get(session_id),
            lambda: bob_repo.rename(session_id, "偷改"),
            lambda: bob_repo.set_pinned(session_id),
            lambda: bob_repo.archive(session_id),
            lambda: bob_repo.unarchive(session_id),
            lambda: bob_repo.append_message(session_id, "user", "入侵"),
            lambda: bob_repo.list_messages(session_id),
            lambda: bob_repo.delete(session_id),
            lambda: bob_service.get_session_with_messages(session_id),
            lambda: bob_service.append_exchange(session_id, "越权", "越权"),
            lambda: bob_service.delete(session_id),
        ]
        for call in cross_tenant_calls:
            with pytest.raises(SessionNotFound):
                call()
        with pytest.raises(SessionNotFound):
            alice_repo.get("S-NOT-EXIST")

        # Alice 的数据完全未被改动
        secret = alice_repo.get(session_id)
        assert secret.title == "alice 私有会话" and secret.pinned is False and secret.archived is False
        assert [m.content for m in alice_repo.list_messages(session_id)] == ["今天学什么？", "复习数据库范式。"]
        assert alice_conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert alice_conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 2
    finally:
        alice_conn.close()
        bob_conn.close()


def test_messages_persist_across_connections_and_instances(session_db):
    conn, ctx = _open_identity(session_db, "carol")
    try:
        service = SessionService(conn, ctx)
        session_id = service.create_session("线性代数")["session_id"]
        # 先把时间戳改成旧值，确定追加消息会推进 last_message_at
        conn.execute(
            "UPDATE sessions SET last_message_at = '2020-01-01T00:00:00Z' WHERE session_id = ?",
            (session_id,),
        )
        exchange = service.append_exchange(session_id, "矩阵可逆的条件？", "行列式非零。")
        assert [m["role"] for m in exchange["messages"]] == ["user", "assistant"]
        assert exchange["messages"][0]["content"] == "矩阵可逆的条件？"
        assert exchange["session"]["last_message_at"] > "2020-01-01T00:00:00Z"
        assert exchange["session"]["last_message_at"] == exchange["messages"][-1]["created_at"]
    finally:
        conn.close()

    # 新连接 + 新 Repository/Service 实例：历史来自数据库而非进程内状态
    fresh = connect(session_db)
    try:
        fresh_ctx = TenantContext(ctx.tenant_id, ctx.user_id)
        fresh_repo = SessionRepository(fresh, fresh_ctx)
        fresh_service = SessionService(fresh, fresh_ctx)
        loaded = fresh_service.get_session_with_messages(session_id)
        assert loaded["session"]["title"] == "线性代数"
        assert [m["role"] for m in loaded["messages"]] == ["user", "assistant"]
        assert [m["content"] for m in loaded["messages"]] == ["矩阵可逆的条件？", "行列式非零。"]

        third = fresh_repo.append_message(session_id, "user", "特征值怎么求？")
        history = fresh_repo.list_messages(session_id)
        assert [m.content for m in history] == ["矩阵可逆的条件？", "行列式非零。", "特征值怎么求？"]
        assert history[-1].message_id == third.message_id
        tail = fresh_repo.list_messages(session_id, limit=2)
        assert [m.content for m in tail] == ["行列式非零。", "特征值怎么求？"]
    finally:
        fresh.close()
