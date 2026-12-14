from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from auth.context import TenantContext


class ProposalError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PersistentProposalStore:
    """租户隔离、落库的 Proposal 存储；确认前绝不执行写操作。"""

    def __init__(self, conn: sqlite3.Connection, context: TenantContext, *, ttl_seconds: int = 600) -> None:
        self._conn = conn
        self._ctx = context
        self._ttl = max(1, int(ttl_seconds))

    def _ensure_session(self, session_id: str) -> None:
        row = self._conn.execute(
            "SELECT 1 FROM sessions WHERE session_id=? AND tenant_id=?",
            (session_id, self._ctx.tenant_id),
        ).fetchone()
        if row is None:
            raise ProposalError("SESSION_NOT_FOUND", "会话不存在或不属于当前租户")

    def _public(self, row: sqlite3.Row) -> dict[str, Any]:
        items = self._conn.execute(
            "SELECT item_index, target_id, payload_json, consumed FROM proposal_items "
            "WHERE proposal_id=? ORDER BY item_index",
            (row["proposal_id"],),
        ).fetchall()
        return {
            "proposal_id": row["proposal_id"],
            "session_id": row["session_id"],
            "operation": row["operation"],
            "status": row["status"],
            "expires_at": row["expires_at"],
            "items": [
                {
                    "index": item[0],
                    "target_id": item[1],
                    "payload": json.loads(item[2]),
                    "consumed": bool(item[3]),
                }
                for item in items
            ],
        }

    def request(
        self,
        *,
        session_id: str,
        operation: str,
        payload: dict[str, Any],
        target_id: int | None = None,
    ) -> dict[str, Any]:
        if not operation or not isinstance(payload, dict):
            raise ProposalError("INVALID_PROPOSAL", "提案缺少操作或参数")
        self._ensure_session(session_id)
        now = _now()
        expires = _iso(now + timedelta(seconds=self._ttl))
        existing = self.latest(session_id)
        if existing is not None and existing["status"] == "proposed" and existing["operation"] == operation:
            # 同一会话、同一操作的连续写请求合并成一个多条目提案（例如批量延期）。
            next_index = max((item["index"] for item in existing["items"]), default=-1) + 1
            self._conn.execute("UPDATE proposals SET expires_at=? WHERE proposal_id=? AND tenant_id=?", (expires, existing["proposal_id"], self._ctx.tenant_id))
            self._conn.execute(
                "INSERT INTO proposal_items(proposal_id, item_index, target_id, payload_json) VALUES (?, ?, ?, ?)",
                (existing["proposal_id"], next_index, target_id, json.dumps(payload, ensure_ascii=False, sort_keys=True)),
            )
            return self.get(existing["proposal_id"])  # type: ignore[return-value]
        proposal_id = "P-" + uuid.uuid4().hex[:10].upper()
        try:
            self._conn.execute(
                "UPDATE proposals SET status='superseded' WHERE tenant_id=? AND session_id=? AND status IN ('proposed','confirmed')",
                (self._ctx.tenant_id, session_id),
            )
            self._conn.execute(
                "INSERT INTO proposals(proposal_id, tenant_id, session_id, operation, status, expires_at) "
                "VALUES (?, ?, ?, ?, 'proposed', ?)",
                (proposal_id, self._ctx.tenant_id, session_id, operation, expires),
            )
            self._conn.execute(
                "INSERT INTO proposal_items(proposal_id, item_index, target_id, payload_json) VALUES (?, 0, ?, ?)",
                (proposal_id, target_id, json.dumps(payload, ensure_ascii=False, sort_keys=True)),
            )
        except sqlite3.Error:
            raise ProposalError("DB_ERROR", "保存提案失败") from None
        return self.get(proposal_id)  # type: ignore[return-value]

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT proposal_id, session_id, operation, status, expires_at FROM proposals "
            "WHERE proposal_id=? AND tenant_id=?",
            (proposal_id, self._ctx.tenant_id),
        ).fetchone()
        if row is None:
            return None
        if row["status"] in {"proposed", "confirmed"} and row["expires_at"] < _iso(_now()):
            self._conn.execute("UPDATE proposals SET status='expired' WHERE proposal_id=?", (proposal_id,))
            row = self._conn.execute(
                "SELECT proposal_id, session_id, operation, status, expires_at FROM proposals WHERE proposal_id=?",
                (proposal_id,),
            ).fetchone()
        return self._public(row)

    def latest(self, session_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT proposal_id, session_id, operation, status, expires_at FROM proposals "
            "WHERE tenant_id=? AND session_id=? ORDER BY created_at DESC LIMIT 1",
            (self._ctx.tenant_id, session_id),
        ).fetchone()
        return self._public(row) if row is not None else None

    def confirm(self, session_id: str, proposal_id: str) -> dict[str, Any]:
        self._ensure_session(session_id)
        proposal = self.get(proposal_id)
        if proposal is None or proposal["session_id"] != session_id:
            raise ProposalError("PROPOSAL_NOT_FOUND", "提案不存在")
        if proposal["status"] == "expired":
            raise ProposalError("PROPOSAL_EXPIRED", "提案已过期")
        if proposal["status"] != "proposed":
            raise ProposalError("PROPOSAL_NOT_CONFIRMABLE", "提案当前不可确认")
        self._conn.execute(
            "UPDATE proposals SET status='confirmed' WHERE proposal_id=? AND tenant_id=? AND status='proposed'",
            (proposal_id, self._ctx.tenant_id),
        )
        return self.get(proposal_id)  # type: ignore[return-value]

    def reject(self, session_id: str, proposal_id: str) -> dict[str, Any]:
        self._ensure_session(session_id)
        proposal = self.get(proposal_id)
        if proposal is None or proposal["session_id"] != session_id:
            raise ProposalError("PROPOSAL_NOT_FOUND", "提案不存在")
        if proposal["status"] not in {"proposed", "confirmed"}:
            raise ProposalError("PROPOSAL_NOT_REJECTABLE", "提案当前不可拒绝")
        self._conn.execute("UPDATE proposals SET status='rejected' WHERE proposal_id=? AND tenant_id=?", (proposal_id, self._ctx.tenant_id))
        return self.get(proposal_id)  # type: ignore[return-value]

    def load_confirmed_item(self, proposal_id: str, item_index: int = 0) -> tuple[dict[str, Any], int]:
        proposal = self.get(proposal_id)
        if proposal is None:
            raise ProposalError("PROPOSAL_NOT_FOUND", "提案不存在")
        if proposal["status"] == "expired":
            raise ProposalError("PROPOSAL_EXPIRED", "提案已过期")
        if proposal["status"] != "confirmed":
            raise ProposalError("PROPOSAL_NOT_CONFIRMED", "提案尚未确认，不能执行")
        for item in proposal["items"]:
            if item["index"] == item_index:
                if item["consumed"]:
                    raise ProposalError("PROPOSAL_CONSUMED", "提案条目已执行")
                return item["payload"], item_index
        raise ProposalError("PROPOSAL_ITEM_NOT_FOUND", "提案条目不存在")

    def consume(self, proposal_id: str, item_index: int = 0) -> None:
        self._conn.execute(
            "UPDATE proposal_items SET consumed=1 WHERE proposal_id=? AND item_index=?",
            (proposal_id, item_index),
        )
        pending = self._conn.execute(
            "SELECT COUNT(*) FROM proposal_items WHERE proposal_id=? AND consumed=0",
            (proposal_id,),
        ).fetchone()[0]
        if pending == 0:
            self._conn.execute("UPDATE proposals SET status='consumed' WHERE proposal_id=? AND tenant_id=?", (proposal_id, self._ctx.tenant_id))
