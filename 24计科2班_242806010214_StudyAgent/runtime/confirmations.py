from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from tools.errors import ToolError
from tools.normalize import dedupe_key, normalize_payload


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ProposalItem:
    payload: dict[str, str]
    consumed: bool = False
    consumed_at: datetime | None = None


@dataclass
class Proposal:
    proposal_id: str
    session_id: str
    items: list[ProposalItem]
    created_at: datetime
    expires_at: datetime
    status: str = "proposed"
    confirmed_at: datetime | None = None
    rejected_at: datetime | None = None

    def to_public(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "session_id": self.session_id,
            "status": self.status,
            "created_at": _iso(self.created_at),
            "expires_at": _iso(self.expires_at),
            "confirmed_at": _iso(self.confirmed_at),
            "items": [
                {"payload": dict(item.payload), "consumed": item.consumed}
                for item in self.items
            ],
        }


class ConfirmationStore:
    """In-memory, session-scoped proposals for user-confirmed writes.

    The LLM never sees this object directly; the runtime creates proposals,
    records the user's confirmation, and create_task matches the four
    normalized fields against an unconsumed confirmed item.
    """

    def __init__(
        self,
        ttl_seconds: int | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        if ttl_seconds is None:
            try:
                ttl_seconds = int(os.getenv("CONFIRM_TTL_SECONDS", "600"))
            except ValueError:
                ttl_seconds = 600
        self.ttl_seconds = max(1, int(ttl_seconds))
        self._now = now_fn or _utcnow
        self._proposals: dict[str, Proposal] = {}
        self._latest: dict[str, str] = {}

    def _refresh(self, proposal: Proposal) -> Proposal:
        if proposal.status in {"proposed", "confirmed"} and self._now() >= proposal.expires_at:
            proposal.status = "expired"
        return proposal

    def _latest_for(self, session_id: str) -> Proposal | None:
        proposal_id = self._latest.get(session_id)
        if not proposal_id:
            return None
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return None
        return self._refresh(proposal)

    def _get(self, session_id: str, proposal_id: str) -> Proposal:
        proposal = self._proposals.get(proposal_id)
        if proposal is None or proposal.session_id != session_id:
            raise ToolError(
                "CONFIRMATION_REQUIRED",
                "没有找到可用的确认提案，请先生成计划并确认",
            )
        return self._refresh(proposal)

    def propose(self, session_id: str, items: list[dict[str, Any]]) -> Proposal:
        if not session_id:
            raise ToolError("INTERNAL_ERROR", "缺少会话标识")
        if not items:
            raise ToolError("INVALID_ARGUMENT", "提案至少包含一个待办")

        normalized_items = [ProposalItem(normalize_payload(item)) for item in items]
        previous = self._latest_for(session_id)
        if previous and previous.status in {"proposed", "confirmed"}:
            previous.status = "superseded"

        now = self._now()
        proposal_id = "P-" + uuid.uuid4().hex[:10].upper()
        while proposal_id in self._proposals:
            proposal_id = "P-" + uuid.uuid4().hex[:10].upper()

        proposal = Proposal(
            proposal_id=proposal_id,
            session_id=session_id,
            items=normalized_items,
            created_at=now,
            expires_at=now + timedelta(seconds=self.ttl_seconds),
        )
        self._proposals[proposal_id] = proposal
        self._latest[session_id] = proposal_id
        return proposal

    def confirm(self, session_id: str, proposal_id: str) -> Proposal:
        proposal = self._get(session_id, proposal_id)
        if proposal.status == "expired":
            raise ToolError("CONFIRMATION_EXPIRED", "提案已过期，请重新生成计划并确认")
        if proposal.status != "proposed":
            raise ToolError("CONFIRMATION_REQUIRED", "该提案当前不可确认")
        proposal.status = "confirmed"
        proposal.confirmed_at = self._now()
        return proposal

    def reject(self, session_id: str, proposal_id: str) -> Proposal:
        proposal = self._get(session_id, proposal_id)
        if proposal.status == "expired":
            raise ToolError("CONFIRMATION_EXPIRED", "提案已过期")
        if proposal.status not in {"proposed", "confirmed"}:
            raise ToolError("CONFIRMATION_REQUIRED", "该提案当前不可拒绝")
        proposal.status = "rejected"
        proposal.rejected_at = self._now()
        return proposal

    def find_confirmed(
        self, session_id: str, payload: dict[str, str]
    ) -> tuple[Proposal, int]:
        proposal = self._latest_for(session_id)
        if proposal is None:
            raise ToolError(
                "CONFIRMATION_REQUIRED",
                "还没有经过用户确认的待办提案，请先生成计划并确认",
            )
        if proposal.status == "expired":
            raise ToolError("CONFIRMATION_EXPIRED", "提案已过期，请重新生成计划并确认")
        if proposal.status in {"proposed", "rejected", "superseded"}:
            raise ToolError("CONFIRMATION_REQUIRED", "待办提案尚未被用户确认")
        if proposal.status == "consumed":
            raise ToolError("CONFIRMATION_EXPIRED", "提案中的待办已全部处理")
        if proposal.status != "confirmed":
            raise ToolError("INTERNAL_ERROR", "提案状态异常")

        key = dedupe_key(payload)
        consumed_match = False
        for index, item in enumerate(proposal.items):
            if dedupe_key(item.payload) != key:
                continue
            if not item.consumed:
                return proposal, index
            consumed_match = True

        if consumed_match:
            raise ToolError("CONFIRMATION_EXPIRED", "该待办已经创建过，确认已失效")
        raise ToolError(
            "CONFIRMATION_MISMATCH",
            "待办内容与已确认的提案不一致，请重新生成计划并确认",
        )

    def append(self, proposal_id: str, payload: dict[str, Any]) -> Proposal:
        """Append one more item to an unconfirmed draft proposal."""
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            raise ToolError(
                "CONFIRMATION_REQUIRED",
                "没有找到可追加的提案，请重新生成计划",
            )
        self._refresh(proposal)
        if proposal.status == "expired":
            raise ToolError("CONFIRMATION_EXPIRED", "提案已过期，请重新生成计划")
        if proposal.status != "proposed":
            raise ToolError("CONFIRMATION_REQUIRED", "提案已被确认或已结束，不能追加")

        normalized = normalize_payload(payload)
        key = dedupe_key(normalized)
        for item in proposal.items:
            if dedupe_key(item.payload) == key:
                return proposal
        proposal.items.append(ProposalItem(normalized))
        return proposal

    def consume(self, proposal_id: str, index: int) -> None:
        proposal = self._proposals.get(proposal_id)
        if proposal is None or not (0 <= index < len(proposal.items)):
            return
        proposal.items[index].consumed = True
        proposal.items[index].consumed_at = self._now()
        if all(item.consumed for item in proposal.items):
            proposal.status = "consumed"

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return None
        return self._refresh(proposal).to_public()

    def latest(self, session_id: str) -> Proposal | None:
        return self._latest_for(session_id)
