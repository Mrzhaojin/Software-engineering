from __future__ import annotations

import pytest

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from db.v2_repositories import TaskNotFound, TaskValidationError, TenantTaskRepository


@pytest.fixture()
def repo_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-REPO")
    return db_path


def _two_tenants(db_path):
    conn = connect(db_path)
    auth = AuthService(conn)
    alice = auth.register("INV-REPO", "alice", "password123")
    bob_invite = auth.create_invite(max_uses=1)
    bob = auth.register(bob_invite, "bob", "password123")
    return conn, alice, bob


def test_tenant_task_repository_isolates_reads_and_writes(repo_db):
    conn, alice, bob = _two_tenants(repo_db)
    try:
        alice_repo = TenantTaskRepository(conn, TenantContext(alice.tenant_id, alice.user_id))
        bob_repo = TenantTaskRepository(conn, TenantContext(bob.tenant_id, bob.user_id))
        task = alice_repo.create(title="数据库作业", course="数据库", due_at="2026-12-20", priority="high")

        assert [t.task_id for t in alice_repo.list()] == [task.task_id]
        assert bob_repo.list() == []
        with pytest.raises(TaskNotFound):
            bob_repo.get(task.task_id)
        with pytest.raises(TaskNotFound):
            bob_repo.update(task.task_id, title="偷改")
        with pytest.raises(TaskNotFound):
            bob_repo.delete(task.task_id)

        # 同一组 title/course/due 在不同租户允许；同租户重复拒绝
        bob_task = bob_repo.create(title="数据库作业", course="数据库", due_at="2026-12-20")
        assert bob_task.task_id != task.task_id
        with pytest.raises(TaskValidationError) as duplicate:
            alice_repo.create(title="数据库作业", course="数据库", due_at="2026-12-20")
        assert duplicate.value.code == "DUPLICATE_TASK"
    finally:
        conn.close()


def test_tenant_task_lifecycle(repo_db):
    conn, alice, _ = _two_tenants(repo_db)
    try:
        repo = TenantTaskRepository(conn, TenantContext(alice.tenant_id, alice.user_id))
        task = repo.create(title="网络实验", course="计算机网络", due_at="2026-12-18", priority="medium", notes="先做实验一")

        moved = repo.reschedule(task.task_id, "2026-12-22")
        assert moved.due_at == "2026-12-22"
        completed = repo.complete(task.task_id)
        assert completed.status == "done" and completed.completed_at
        reopened = repo.reopen(task.task_id)
        assert reopened.status == "todo" and reopened.completed_at is None

        archived = repo.archive(task.task_id)
        assert archived.archived_at
        assert repo.list() == []
        assert [t.task_id for t in repo.list(include_archived=True)] == [task.task_id]
        repo.unarchive(task.task_id)
        assert [t.task_id for t in repo.list()] == [task.task_id]

        repo.delete(task.task_id)
        with pytest.raises(TaskNotFound):
            repo.get(task.task_id)
    finally:
        conn.close()
