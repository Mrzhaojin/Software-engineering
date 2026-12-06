from __future__ import annotations

from datetime import date
from typing import Any, Callable

from agent.loop import AgentLoop, AgentTurnResult


class ChatController:
    """Boundary/Controller: HTTP routes own validation; this class owns Agent use-cases."""

    def __init__(
        self,
        agent: AgentLoop,
        today_provider: Callable[[], date],
    ) -> None:
        self.agent = agent
        self._today = today_provider

    def chat(self, session_id: str, message: str, conn: Any) -> AgentTurnResult:
        return self.agent.run_turn(
            session_id,
            message,
            conn,
            today=self._today(),
        )

    def confirm(self, session_id: str, proposal_id: str, conn: Any) -> AgentTurnResult:
        self.agent.confirm(session_id, proposal_id)
        return self.agent.run_turn(
            session_id,
            "我已确认这个提案，请创建其中的待办。",
            conn,
            today=self._today(),
            event={"type": "confirm", "proposal_id": proposal_id},
        )

    def execute(self, session_id: str, proposal_id: str, conn: Any) -> AgentTurnResult:
        return self.agent.run_turn(
            session_id,
            "继续创建已确认提案中的待办。",
            conn,
            today=self._today(),
            event={"type": "confirm", "proposal_id": proposal_id},
        )

    def reject(self, session_id: str, proposal_id: str, conn: Any) -> AgentTurnResult:
        self.agent.reject(session_id, proposal_id)
        return self.agent.run_turn(
            session_id,
            "我拒绝这个提案，请不要创建。",
            conn,
            today=self._today(),
            event={"type": "reject", "proposal_id": proposal_id},
        )

    def latest_proposal(self, session_id: str):
        return self.agent.latest_proposal(session_id)

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        return self.agent.get_proposal(proposal_id)
