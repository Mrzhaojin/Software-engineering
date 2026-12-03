from __future__ import annotations

from typing import Any

from runtime.confirmations import ConfirmationStore, Proposal


class ProposalCoordinator:
    """Application-level facade for proposal lifecycle; keeps AgentLoop thin."""

    def __init__(self, store: ConfirmationStore) -> None:
        self._store = store

    def propose(self, session_id: str, args: dict[str, Any]) -> Proposal:
        return self._store.propose(session_id, [args])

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
