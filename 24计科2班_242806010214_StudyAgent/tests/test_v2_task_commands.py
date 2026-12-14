from __future__ import annotations

import pytest

from auth.context import TenantContext
from auth.service import AuthService
from db.connection import connect
from db.migrate import migrate
from runtime.persistent_proposals import PersistentProposalStore, ProposalError
from services.task_commands import TaskCommandService


@pytest.fixture()
def proposal_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-PROP")
    return db_path


def _setup_users_sessions(db_path):
    conn = connect(db_path)
    auth = AuthService(conn)
    alice = auth.register("INV-PROP", "alice", "password123")
    bob_invite = auth.create_invite(max_uses=1)
    bob = auth.register(bob_invite, "bob", "password123")
    conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-alice', ?, ?)", (alice.tenant_id, alice.user_id))
    conn.execute("INSERT INTO sessions(session_id, tenant_id, user_id) VALUES ('s-bob', ?, ?)", (bob.tenant_id, bob.user_id))
    return conn, alice, bob


def test_proposal_must_be_confirmed_before_task_write_and_persists(proposal_db):
    conn, alice, bob = _setup_users_sessions(proposal_db)
    try:
        alice_ctx = TenantContext(alice.tenant_id, alice.user_id)
        bob_ctx = TenantContext(bob.tenant_id, bob.user_id)
        service = TaskCommandService(conn, alice_ctx)
        proposal = service.request("s-alice", "create", {
            "title": "软件工程作业", "course": "软件工程", "due_at": "2026-12-22", "priority": "high",
        })
        assert proposal["status"] == "proposed"

        with pytest.raises(ProposalError) as exc:
            service.execute(proposal["proposal_id"])
        assert exc.value.code == "PROPOSAL_NOT_CONFIRMED"
        assert conn.execute("SELECT COUNT(*) FROM tasks WHERE tenant_id=?", (alice.tenant_id,)).fetchone()[0] == 0

        # 新实例仍能读到提案，证明落库而非内存
        fresh = PersistentProposalStore(conn, alice_ctx)
        assert fresh.get(proposal["proposal_id"])["status"] == "proposed"
        fresh.confirm("s-alice", proposal["proposal_id"])
        result = service.execute(proposal["proposal_id"])
        assert result["task"].title == "软件工程作业"
        assert fresh.get(proposal["proposal_id"])["status"] == "consumed"
        with pytest.raises(ProposalError):
            service.execute(proposal["proposal_id"])

        # 另一个租户不能确认/读取 Alice 的提案
        bob_store = PersistentProposalStore(conn, bob_ctx)
        assert bob_store.get(proposal["proposal_id"]) is None
        with pytest.raises(ProposalError) as cross:
            bob_store.confirm("s-bob", proposal["proposal_id"])
        assert cross.value.code == "PROPOSAL_NOT_FOUND"
    finally:
        conn.close()


def test_task_command_lifecycle_via_proposals(proposal_db):
    conn, alice, _ = _setup_users_sessions(proposal_db)
    try:
        service = TaskCommandService(conn, TenantContext(alice.tenant_id, alice.user_id))
        create = service.request("s-alice", "create", {
            "title": "网络实验", "course": "计算机网络", "due_at": "2026-12-18",
        })
        service.confirm("s-alice", create["proposal_id"])
        task = service.execute(create["proposal_id"])["task"]
        task_id = task.task_id

        def run(operation, payload):
            proposal = service.request("s-alice", operation, payload)
            service.confirm("s-alice", proposal["proposal_id"])
            return service.execute(proposal["proposal_id"])

        moved = run("reschedule", {"task_id": task_id, "new_due_at": "2026-12-24"})
        assert moved["task"].due_at == "2026-12-24"
        done = run("complete", {"task_id": task_id})
        assert done["task"].status == "done"
        reopened = run("reopen", {"task_id": task_id})
        assert reopened["task"].status == "todo"
        archived = run("archive", {"task_id": task_id})
        assert archived["task"].archived_at
        deleted = run("delete", {"task_id": task_id})
        assert deleted["deleted"] is True
    finally:
        conn.close()
