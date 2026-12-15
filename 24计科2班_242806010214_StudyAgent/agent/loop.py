from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agent.llm import AssistantMessage, LLMClient, LLMError, ToolCall
from agent.logger import JsonlLogger
from agent.prompts import build_system_prompt
from agent.session import SessionStore
from agent.proposal_coordinator import ProposalCoordinator
from runtime.confirmations import Proposal
from tools import TOOL_DEFINITIONS, ToolRegistry, build_default_registry
from tools.context import ToolContext
from tools.errors import ToolError, error_envelope


# 模型偶尔会“口头声称已生成待确认提案”却没有真正调用写工具；
# 这种回复没有卡片、也不能写库，必须在校验层拦下并要求重试。
_V2_PROPOSAL_CLAIM_RE = re.compile(
    r"已生成.{0,16}待确认提案|请在卡片上确认|请在界面.{0,8}确认|提案\s*ID\s*[:：]|点击卡片.{0,8}确认"
)


class _NullLogger:
    def log(self, event: str, **fields: Any) -> None:
        return None


@dataclass
class ToolCallTrace:
    name: str
    arguments: dict[str, Any]
    ok: bool
    error_code: str | None
    duration_ms: int
    result: dict[str, Any]


@dataclass
class AgentTurnResult:
    reply: str
    proposal: dict[str, Any] | None
    tool_calls: list[ToolCallTrace] = field(default_factory=list)
    steps: int = 0
    error: str | None = None


class AgentLoop:
    """Single-agent loop: LLM selects tools, runtime executes them."""

    def __init__(
        self,
        llm: LLMClient | None,
        confirmations: Any,
        sessions: SessionStore | None = None,
        logger: Any | None = None,
        *,
        max_steps: int = 8,
        tool_registry: ToolRegistry | None = None,
        proposals: ProposalCoordinator | None = None,
        definitions: list[dict[str, Any]] | None = None,
        enable_v1_proposal_bridge: bool = True,
    ) -> None:
        self.llm = llm
        self.confirmations = confirmations
        self.tools = tool_registry or build_default_registry()
        self.proposals = proposals or ProposalCoordinator(confirmations)
        self.definitions = definitions or TOOL_DEFINITIONS
        self.enable_v1_proposal_bridge = enable_v1_proposal_bridge
        self.sessions = sessions or SessionStore()
        self.logger = logger or _NullLogger()
        self.max_steps = max(1, max_steps)

    @property
    def model_name(self) -> str:
        return getattr(self.llm, "model", "unconfigured")

    def run_turn(
        self,
        session_id: str,
        user_message: str,
        conn: Any,
        *,
        today: date | None = None,
        event: dict[str, Any] | None = None,
        tenant_context: Any | None = None,
        approved_proposal_id: str | None = None,
        proposal_index: int = 0,
    ) -> AgentTurnResult:
        if self.llm is None:
            return AgentTurnResult(
                reply="模型未配置：请设置 DEEPSEEK_API_KEY（或 LLM_API_KEY）后重启服务。",
                proposal=None,
                error="LLM_NOT_CONFIGURED",
            )

        today = today or date.today()
        ctx = ToolContext(
            conn=conn,
            confirmations=self.confirmations,
            session_id=session_id,
            today=today,
            tenant_context=tenant_context,
            approved_proposal_id=approved_proposal_id,
            proposal_index=proposal_index,
        )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(today, v2=not self.enable_v1_proposal_bridge)}
        ]
        messages.extend(self.sessions.history(session_id))

        event_view = self._proposal_view(None, event)
        if event is not None:
            messages.append({"role": "system", "content": self._event_prompt(event, event_view)})

        user_text = user_message.strip() or "（用户操作）"
        wants_reminder_state = bool(
            "提醒" in user_text
            and any(word in user_text for word in ("取消", "删掉", "有哪些", "查看", "状态", "稍后", "延后", "列表", "情况"))
        )
        messages.append({"role": "user", "content": user_text})
        self.sessions.append(session_id, {"role": "user", "content": user_text})

        proposal_id: str | None = None
        v2_proposal_view: dict[str, Any] | None = None
        proposal_claim_retries = 0
        reminder_lookup_retries = 0
        turn_tool_names: set[str] = set()
        allow_new_proposal = event is None
        traces: list[ToolCallTrace] = []
        reply: str | None = None
        error: str | None = None
        steps = 0

        for step in range(1, self.max_steps + 1):
            steps = step
            self._log(
                "llm_request",
                session_id=session_id,
                step=step,
                model=self.model_name,
                message_count=len(messages),
                tools=self.tools.names(),
            )
            started = time.perf_counter()
            try:
                assistant = self.llm.chat(messages, self.definitions)
            except LLMError as exc:
                self._log(
                    "llm_error",
                    session_id=session_id,
                    step=step,
                    status=exc.status,
                    message=str(exc),
                    detail=exc.detail,
                )
                return AgentTurnResult(
                    reply=f"模型调用失败：{exc}",
                    proposal=self._proposal_view(proposal_id, event),
                    tool_calls=traces,
                    steps=steps,
                    error="LLM_ERROR",
                )
            except Exception as exc:
                self._log(
                    "llm_error",
                    session_id=session_id,
                    step=step,
                    message=str(exc),
                )
                return AgentTurnResult(
                    reply="模型调用出现异常，请稍后重试。",
                    proposal=self._proposal_view(proposal_id, event),
                    tool_calls=traces,
                    steps=steps,
                    error="LLM_ERROR",
                )

            duration_ms = int((time.perf_counter() - started) * 1000)
            self._log(
                "llm_response",
                session_id=session_id,
                step=step,
                content=assistant.content,
                tool_calls=[
                    {"name": call.name, "arguments": call.arguments}
                    for call in assistant.tool_calls
                ],
                usage=assistant.usage,
                duration_ms=duration_ms,
            )

            assistant_message = self._assistant_message(assistant)
            messages.append(assistant_message)
            claim_without_proposal = (
                not self.enable_v1_proposal_bridge
                and v2_proposal_view is None
                and not assistant.tool_calls
                and bool(_V2_PROPOSAL_CLAIM_RE.search((assistant.content or "").strip()))
            )
            reminder_state_unchecked = (
                not self.enable_v1_proposal_bridge
                and wants_reminder_state
                and not assistant.tool_calls
                and not ({"list_reminders", "cancel_reminder", "snooze_reminder"} & turn_tool_names)
            )
            # 不把“口头声称有提案/凭历史回答提醒状态”的假回复写进会话历史。
            if not (claim_without_proposal or reminder_state_unchecked):
                self.sessions.append(session_id, assistant_message)

            if not assistant.tool_calls:
                reply = (assistant.content or "").strip() or "抱歉，我没有生成有效回复。"
                if claim_without_proposal and proposal_claim_retries < 1:
                    proposal_claim_retries += 1
                    self._log(
                        "proposal_claim_retry",
                        session_id=session_id,
                        step=step,
                        message="reply claimed proposal without tool call; retrying once",
                    )
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                "内部校验（用户不可见）：你上一条候选回复没有调用写工具，已被丢弃；用户没有看到它，"
                                "也没有任何提案 ID。不要向用户道歉，不要提及上一条回复、未调用工具或无效提案 ID。"
                                "请立即调用对应写工具（如 set_reminder、delete_task、create_task、update_task、"
                                "reschedule_task 等）生成提案，然后简洁回复：已生成待确认提案，请在卡片确认。"
                            ),
                        }
                    )
                    reply = None
                    continue
                if reminder_state_unchecked and reminder_lookup_retries < 1:
                    reminder_lookup_retries += 1
                    self._log(
                        "reminder_lookup_retry",
                        session_id=session_id,
                        step=step,
                        message="reminder state/cancel request answered without list_reminders; retrying once",
                    )
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                "内部校验（用户不可见）：用户请求涉及提醒状态或取消，但本轮尚未调用 list_reminders；"
                                "上一条候选回复已被丢弃，用户未看到。不要凭历史回答，不要道歉，不要提及内部校验。"
                                "请先调用 list_reminders 获取最新提醒；若存在 pending/snoozed 的提醒，再调用 "
                                "cancel_reminder（或 snooze_reminder）生成待确认提案；没有则如实说明。"
                            ),
                        }
                    )
                    reply = None
                    continue
                if claim_without_proposal:
                    reply = (
                        "系统校验：本轮没有生成可确认的提案，未执行任何写入。"
                        "请重新发送指令，或到“工具调用记录”查看工具错误。"
                    )
                    error = "PROPOSAL_NOT_CREATED"
                    self.sessions.append(session_id, {"role": "assistant", "content": reply})
                elif reminder_state_unchecked:
                    reply = (
                        "系统校验：本轮没有查询或取消任何提醒，未执行变更。"
                        "请重新发送指令，或直接到右侧“提醒”列表点“取消”。"
                    )
                    error = "REMINDER_LOOKUP_REQUIRED"
                    self.sessions.append(session_id, {"role": "assistant", "content": reply})
                break

            for call in assistant.tool_calls:
                turn_tool_names.add(call.name)
                arguments, parse_error = self._parse_arguments(call)
                tool_started = time.perf_counter()
                if parse_error:
                    result = error_envelope("INVALID_ARGUMENT", parse_error)
                else:
                    result = self._execute_tool_call(call.name, arguments, ctx)

                if (
                    self.enable_v1_proposal_bridge
                    and
                    call.name == "create_task"
                    and allow_new_proposal
                    and isinstance(arguments, dict)
                    and isinstance(result, dict)
                    and result.get("ok") is False
                ):
                    code = (result.get("error") or {}).get("code")
                    if code in {"CONFIRMATION_REQUIRED", "CONFIRMATION_EXPIRED"}:
                        try:
                            proposal = self.proposals.register_from_tool_call(
                                session_id, arguments, proposal_id
                            )
                            proposal_id = proposal.proposal_id
                            result["error"].setdefault("details", {})[
                                "proposal"
                            ] = proposal.to_public()
                            result["error"]["message"] = (
                                "已登记为待确认提案，尚未写库；请向用户展示 "
                                "proposal_id 并等待确认"
                            )
                        except ToolError as exc:
                            self._log(
                                "proposal_error",
                                session_id=session_id,
                                step=step,
                                code=exc.code,
                                message=exc.message,
                            )

                if isinstance(result, dict) and result.get("ok") is False:
                    details = (result.get("error") or {}).get("details") or {}
                    candidate = details.get("proposal")
                    if isinstance(candidate, dict):
                        v2_proposal_view = candidate

                duration_tool = int((time.perf_counter() - tool_started) * 1000)
                error_code = None
                if isinstance(result, dict) and result.get("ok") is False:
                    error_code = (result.get("error") or {}).get("code")

                trace = ToolCallTrace(
                    name=call.name,
                    arguments=arguments,
                    ok=bool(isinstance(result, dict) and result.get("ok")),
                    error_code=error_code,
                    duration_ms=duration_tool,
                    result=result,
                )
                traces.append(trace)
                self._log(
                    "tool_call",
                    session_id=session_id,
                    step=step,
                    name=call.name,
                    arguments=arguments,
                    ok=trace.ok,
                    error_code=error_code,
                    duration_ms=duration_tool,
                    result=result,
                )

                tool_message = {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
                messages.append(tool_message)
                self.sessions.append(session_id, tool_message)

        if reply is None:
            reply = "已达到最大工具调用步数，请缩小问题范围后重试。"
            error = "MAX_STEPS"

        if (
            not self.enable_v1_proposal_bridge
            and v2_proposal_view is None
            and _V2_PROPOSAL_CLAIM_RE.search(reply or "")
        ):
            reply = (
                "系统校验：本轮没有生成可确认的提案，未执行任何写入。"
                "请重新发送指令，或到“工具调用记录”查看工具错误。"
            )
            error = error or "PROPOSAL_NOT_CREATED"

        # 内部重试的道歉/校验措辞不应泄露给用户（用户从未看到被丢弃的候选回复）。
        if (
            not self.enable_v1_proposal_bridge
            and proposal_claim_retries > 0
            and v2_proposal_view is not None
            and reply
        ):
            cleaned = [
                part
                for part in reply.split("\n\n")
                if not any(
                    token in part
                    for token in ("上一条回复有误", "并未真正调用写工具", "之前提到的提案", "内部校验", "上一条候选回复")
                )
            ]
            reply = "\n\n".join(cleaned).strip() or reply

        proposal_view = self._proposal_view(proposal_id, event) or v2_proposal_view
        self._log(
            "turn_end",
            session_id=session_id,
            steps=steps,
            reply=reply,
            proposal_id=(proposal_view or {}).get("proposal_id"),
            proposal_status=(proposal_view or {}).get("status"),
            error=error,
        )
        return AgentTurnResult(
            reply=reply,
            proposal=proposal_view,
            tool_calls=traces,
            steps=steps,
            error=error,
        )

    def confirm(self, session_id: str, proposal_id: str) -> Proposal:
        """Boundary-facing confirmation; controller never touches ConfirmationStore."""
        return self.proposals.confirm(session_id, proposal_id)

    def reject(self, session_id: str, proposal_id: str) -> Proposal:
        return self.proposals.reject(session_id, proposal_id)

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        return self.proposals.get(proposal_id)

    def latest_proposal(self, session_id: str) -> Proposal | None:
        return self.proposals.latest(session_id)

    def confirm_v2(self, conn: Any, tenant_context: Any, session_id: str, proposal_id: str) -> dict[str, Any]:
        """Confirm + execute a persistent v2 proposal without a second LLM turn."""
        from services.task_commands import TaskCommandService

        service = TaskCommandService(conn, tenant_context)
        service.confirm(session_id, proposal_id)
        return service.execute(proposal_id)

    def _execute_tool_call(self, name: str, arguments: dict[str, Any], ctx: ToolContext) -> dict:
        return self.tools.dispatch(name, arguments, ctx)

    def _parse_arguments(self, call: ToolCall) -> tuple[dict[str, Any], str | None]:
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError:
            return {}, "工具参数不是合法 JSON"
        if not isinstance(arguments, dict):
            return {}, "工具参数必须是 JSON 对象"
        return arguments, None

    def _assistant_message(self, assistant: AssistantMessage) -> dict[str, Any]:
        message: dict[str, Any] = {
            "role": "assistant",
            "content": assistant.content,
        }
        if assistant.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": call.arguments,
                    },
                }
                for call in assistant.tool_calls
            ]
        return message

    def _proposal_view(
        self, proposal_id: str | None, event: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        if proposal_id:
            view = self.proposals.get(proposal_id)
            if view is not None:
                return view
        if event and event.get("proposal_id"):
            return self.proposals.get(event["proposal_id"])
        return None

    def _event_prompt(
        self, event: dict[str, Any], proposal: dict[str, Any] | None
    ) -> str:
        event_type = event.get("type")
        if event_type == "reject":
            return (
                "用户已在界面拒绝当前提案。不要创建任何待办；"
                "请说明没有写库，并询问是否需要重新生成计划。"
            )
        if proposal is None:
            return "用户点击了确认，但没有找到提案。不要创建任何待办，请让用户重新生成计划。"
        items = json.dumps(proposal.get("items", []), ensure_ascii=False)
        return (
            f"用户已在界面确认提案 {proposal['proposal_id']}。"
            f"条目：{items}。现在逐项调用 create_task，参数必须与条目逐字段一致，"
            "不要修改、不要新增；成功后报告真实 task_id，失败则如实说明。"
        )

    def _log(self, event: str, **fields: Any) -> None:
        try:
            self.logger.log(event, **fields)
        except Exception:
            return None
