from __future__ import annotations

from typing import Any

from runtime.confirmations import ConfirmationStore, Proposal


class ProposalCoordinator:
    """Application-level facade for proposal lifecycle; keeps AgentLoop thin."""

    def __init__(self, store: ConfirmationStore) -> None:
        self._store = store

    def propose(self, session_id: str, args: dict[str, Any]) -> Proposal:
        return self._store.propose(session_id, [args])

    def register_from_tool_call(
        self,
        session_id: str,
        args: dict[str, Any],
        proposal_id: str | None = None,
    ) -> Proposal:
        """Register one CONFIRMATION_REQUIRED tool call, creating/appending the draft."""
        if proposal_id is None:
            return self.propose(session_id, args)
        return self.append(proposal_id, args)

    def append(self, proposal_id: str, args: dict[str, Any]) -> Proposal:
        return self._store.append(proposal_id, args)

    def confirm(self, session_id: str, proposal_id: str) -> Proposal:
        return self._store.confirm(session_id, proposal_id)

    def reject(self, session_id: str, proposal_id: str) -> Proposal:
        return self._store.reject(session_id, proposal_id)

    def consume(self, proposal_id: str, index: int) -> None:
        self._store.consume(proposal_id, index)

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        return self._store.get(proposal_id)

    def latest(self, session_id: str) -> Proposal | None:
        return self._store.latest(session_id)
