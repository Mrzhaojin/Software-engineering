from __future__ import annotations

import sqlite3
import json
from typing import Any

from agent.loop import AgentLoop, AgentTurnResult
from auth.context import TenantContext
from runtime.confirmations import ConfirmationStore
from services.session_service import SessionService
from tools.v2_definitions import V2_TOOL_DEFINITIONS
from tools.v2_registry import build_v2_registry


class PersistentSessionAdapter:
    """让 AgentLoop 的 history/append 落到 v2 sessions/messages 表。"""

    def __init__(self, conn: sqlite3.Connection, context: TenantContext) -> None:
        self._service = SessionService(conn, context)

    def history(self, session_id: str) -> list[dict[str, Any]]:
        data = self._service.get_session_with_messages(session_id)
        # 只回放可独立成立的 user/assistant 文本。
        # tool_calls 与 tool 消息不能脱离当轮 assistant.tool_calls 单独回放，否则
        # DeepSeek/OpenAI 兼容接口会因孤立的 tool 消息返回 HTTP 422。
        history = []
        for item in data["messages"]:
            role = item["role"]
            content = (item["content"] or "").strip()
            if role in {"user", "assistant"} and content:
                history.append({"role": role, "content": item["content"]})
        return history

    def append(self, session_id: str, message: dict[str, Any]) -> None:
        role = str(message.get("role") or "assistant")
        content = message.get("content")

        if content is None:
            content = ""
        if role == "tool":
            return
        if role == "assistant" and not str(content).strip():
            # 仅含 tool_calls 的 assistant 消息不落普通消息表；轨迹另存 tool_calls。
            return
        self._service.append_message(session_id, role, str(content))


class V2ChatService:
    """v2 对话：持久化会话 + 租户任务工具 + 持久化提案。"""

    def __init__(self, conn: sqlite3.Connection, context: TenantContext, llm: Any | None, logger: Any | None = None) -> None:
        self._conn = conn
        self._ctx = context
        self._llm = llm
        self._logger = logger

    def chat(self, session_id: str, message: str) -> dict[str, Any]:
        # 先校验会话归属；跨租户会抛 SessionNotFound
        SessionService(self._conn, self._ctx).get_session(session_id)
        adapter = PersistentSessionAdapter(self._conn, self._ctx)
        agent = AgentLoop(
            self._llm,
            ConfirmationStore(),
            sessions=adapter,
            tool_registry=build_v2_registry(),
            definitions=V2_TOOL_DEFINITIONS,
            enable_v1_proposal_bridge=False,
            logger=self._logger,
        )
        result: AgentTurnResult = agent.run_turn(
            session_id,
            message,
            self._conn,
            tenant_context=self._ctx,
        )
        for trace in result.tool_calls:
            self._conn.execute(
                "INSERT INTO tool_calls(session_id, message_id, name, arguments_json, result_json, status, error_code, duration_ms) "
                "VALUES (?, NULL, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    trace.name,
                    json.dumps(trace.arguments, ensure_ascii=False),
                    json.dumps(trace.result, ensure_ascii=False),
                    "ok" if trace.ok else "error",
                    trace.error_code,
                    trace.duration_ms,
                ),
            )
        return {
            "ok": True,
            "reply": result.reply,
            "proposal": result.proposal,
            "tool_calls": [
                {
                    "name": trace.name,
                    "arguments": trace.arguments,
                    "ok": trace.ok,
                    "error_code": trace.error_code,
                    "duration_ms": trace.duration_ms,
                }
                for trace in result.tool_calls
            ],
            "error": result.error,
        }
