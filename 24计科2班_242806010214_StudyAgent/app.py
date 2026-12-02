from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from agent.llm import LLMError, OpenAICompatibleLLM
from agent.logger import JsonlLogger
from agent.loop import AgentLoop, AgentTurnResult
from agent.session import SessionStore
from db.connection import DEFAULT_DB_PATH, connect
from db.init import init_db
from runtime.confirmations import ConfirmationStore
from tools.errors import ToolError

PROJECT_ROOT = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _default_today() -> date:
    raw = os.getenv("STUDYAGENT_TODAY", "").strip()
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return date.today()


_CONFIRM_EXACT = {
    "确认",
    "确认创建",
    "确认添加",
    "确认写入",
    "同意",
    "同意创建",
    "可以创建",
    "好的，确认",
    "好，确认",
}


def _is_explicit_confirmation(message: str) -> bool:
    text = message.strip()
    if not text or len(text) > 30 or text.endswith(("?", "？")):
        return False
    if any(word in text for word in ("不", "拒绝", "取消", "别", "暂不")):
        return False
    if text in _CONFIRM_EXACT or text.startswith("我确认"):
        return True
    return text.startswith(("确认创建", "确认添加", "确认写入", "确认加入"))


def _result_payload(result: AgentTurnResult) -> dict[str, Any]:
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
            }
            for trace in result.tool_calls
        ],
        "steps": result.steps,
        "error": result.error,
    }


def create_app(
    *,
    llm: Any | None = None,
    db_path: str | Path | None = None,
    confirmations: ConfirmationStore | None = None,
    sessions: SessionStore | None = None,
    logger: JsonlLogger | None = None,
    today_provider: Callable[[], date] | None = None,
    llm_error: str | None = None,
) -> Flask:
    _load_dotenv(PROJECT_ROOT / ".env")

    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config["TESTING"] = False

    resolved_db = Path(db_path or os.getenv("STUDYAGENT_DB", str(DEFAULT_DB_PATH)))
    if not resolved_db.is_absolute():
        resolved_db = PROJECT_ROOT / resolved_db
    init_db(resolved_db, reset=False)

    if llm is None and llm_error is None:
        try:
            llm = OpenAICompatibleLLM.from_env()
        except LLMError as exc:
            llm_error = str(exc)

    confirmations = confirmations or ConfirmationStore()
    sessions = sessions or SessionStore()
    logger = logger or JsonlLogger(PROJECT_ROOT / "logs" / "agent.jsonl")
    today_provider = today_provider or _default_today

    agent = AgentLoop(llm, confirmations, sessions, logger)
    app.extensions["studyagent"] = {
        "agent": agent,
        "confirmations": confirmations,
        "sessions": sessions,
        "db_path": resolved_db,
        "llm_error": llm_error,
    }

    def _with_conn(callback):
        conn = connect(resolved_db)
        try:
            return callback(conn)
        finally:
            conn.close()

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            model_name=agent.model_name,
            llm_configured=llm is not None,
            llm_error=llm_error,
        )

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "ok": True,
                "model": agent.model_name,
                "llm_configured": llm is not None,
                "llm_error": llm_error,
            }
        )

    @app.post("/api/chat")
    def chat():
        data = request.get_json(silent=True) or {}
        session_id = str(data.get("session_id") or "").strip()
        message = str(data.get("message") or "").strip()
        if not session_id or not message:
            return jsonify({"ok": False, "error": "session_id 和 message 必填"}), 400
        if len(session_id) > 100 or len(message) > 4000:
            return jsonify({"ok": False, "error": "输入过长"}), 400

        # Typed confirmations are a UI fallback; the button uses /api/confirm.
        event = None
        latest = confirmations.latest(session_id)
        if (
            latest is not None
            and latest.status == "proposed"
            and _is_explicit_confirmation(message)
        ):
            try:
                confirmations.confirm(session_id, latest.proposal_id)
                event = {"type": "confirm", "proposal_id": latest.proposal_id}
                message = "我已确认这个提案，请创建其中的待办。"
            except ToolError:
                event = None

        def run(conn):
            return agent.run_turn(
                session_id,
                message,
                conn,
                today=today_provider(),
                event=event,
            )

        try:
            result = _with_conn(run)
        except Exception:
            app.logger.exception("chat failed")
            return jsonify({"ok": False, "error": "服务器内部错误"}), 500
        return jsonify(_result_payload(result))

    @app.post("/api/confirm")
    def confirm():
        data = request.get_json(silent=True) or {}
        session_id = str(data.get("session_id") or "").strip()
        proposal_id = str(data.get("proposal_id") or "").strip()
        if not session_id or not proposal_id:
            return jsonify({"ok": False, "error": "session_id 和 proposal_id 必填"}), 400
        try:
            confirmations.confirm(session_id, proposal_id)
        except ToolError as exc:
            return jsonify({"ok": False, "error": exc.to_error()}), 400

        def run(conn):
            return agent.run_turn(
                session_id,
                "我已确认这个提案，请创建其中的待办。",
                conn,
                today=today_provider(),
                event={"type": "confirm", "proposal_id": proposal_id},
            )

        try:
            result = _with_conn(run)
        except Exception:
            app.logger.exception("confirm failed")
            return jsonify({"ok": False, "error": "服务器内部错误"}), 500
        return jsonify(_result_payload(result))

    @app.post("/api/execute")
    def execute():
        """Retry a confirmed proposal without confirming it again."""
        data = request.get_json(silent=True) or {}
        session_id = str(data.get("session_id") or "").strip()
        proposal_id = str(data.get("proposal_id") or "").strip()
        if not session_id or not proposal_id:
            return jsonify({"ok": False, "error": "session_id 和 proposal_id 必填"}), 400
        view = confirmations.get(proposal_id)
        if view is None or view.get("session_id") != session_id:
            return jsonify({"ok": False, "error": "提案不存在"}), 400
        if view.get("status") != "confirmed":
            return jsonify({"ok": False, "error": "只有已确认的提案可以继续创建"}), 400

        def run(conn):
            return agent.run_turn(
                session_id,
                "继续创建已确认提案中的待办。",
                conn,
                today=today_provider(),
                event={"type": "confirm", "proposal_id": proposal_id},
            )

        try:
            result = _with_conn(run)
        except Exception:
            app.logger.exception("execute failed")
            return jsonify({"ok": False, "error": "服务器内部错误"}), 500
        return jsonify(_result_payload(result))

    @app.post("/api/reject")
    def reject():
        data = request.get_json(silent=True) or {}
        session_id = str(data.get("session_id") or "").strip()
        proposal_id = str(data.get("proposal_id") or "").strip()
        if not session_id or not proposal_id:
            return jsonify({"ok": False, "error": "session_id 和 proposal_id 必填"}), 400
        try:
            confirmations.reject(session_id, proposal_id)
        except ToolError as exc:
            return jsonify({"ok": False, "error": exc.to_error()}), 400

        def run(conn):
            return agent.run_turn(
                session_id,
                "我拒绝这个提案，请不要创建。",
                conn,
                today=today_provider(),
                event={"type": "reject", "proposal_id": proposal_id},
            )

        try:
            result = _with_conn(run)
        except Exception:
            app.logger.exception("reject failed")
            return jsonify({"ok": False, "error": "服务器内部错误"}), 500
        return jsonify(_result_payload(result))

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        if isinstance(exc, HTTPException):
            return exc
        app.logger.exception("unhandled error")
        return jsonify({"ok": False, "error": "服务器内部错误"}), 500

    return app


if __name__ == "__main__":
    flask_app = create_app()
    flask_app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=False,
    )
