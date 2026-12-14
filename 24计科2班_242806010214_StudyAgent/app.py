from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, redirect, render_template, request, session
from werkzeug.exceptions import HTTPException

from agent.llm import LLMError, OpenAICompatibleLLM
from agent.logger import JsonlLogger
from agent.loop import AgentLoop, AgentTurnResult
from agent.session import SessionStore
from db.connection import DEFAULT_DB_PATH, connect
from db.init import init_db
from runtime.confirmations import ConfirmationStore
from tools.errors import ToolError
from ui.auth_routes import register_auth
from ui.controller import ChatController
from ui.v2_routes import bp as v2_bp, start_reminder_loop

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

    app.config["STUDYAGENT_DB_PATH"] = str(resolved_db)
    app.config["STUDYAGENT_AUTH_ENABLED"] = os.getenv("STUDYAGENT_AUTH_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
    app.secret_key = os.getenv("STUDYAGENT_SECRET_KEY", "studyagent-dev-secret-change-in-production")
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("STUDYAGENT_COOKIE_SECURE", "0").strip().lower() in {"1", "true", "yes", "on"},
    )
    register_auth(app)
    app.register_blueprint(v2_bp)
    if os.getenv("STUDYAGENT_REMINDER_LOOP", "0").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            interval = float(os.getenv("STUDYAGENT_REMINDER_INTERVAL", "60"))
        except ValueError:
            interval = 60.0
        app.extensions["reminder_loop"] = start_reminder_loop(str(resolved_db), interval_seconds=max(5.0, interval))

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
    controller = ChatController(agent, today_provider)
    app.extensions["studyagent"] = {
        "agent": agent,
        "controller": controller,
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
        # v2 默认模式：根路径直接进入新工作台；未登录由 auth 守卫跳转 /login。
        if app.config["STUDYAGENT_AUTH_ENABLED"]:
            return redirect("/v2")
        return render_template(
            "index.html",
            model_name=agent.model_name,
            llm_configured=llm is not None,
            llm_error=llm_error,
            current_user=session.get("username") if app.config["STUDYAGENT_AUTH_ENABLED"] else None,
        )

    @app.get("/v2")
    def v2_workbench():
        if not app.config["STUDYAGENT_AUTH_ENABLED"]:
            return redirect("/")
        return render_template("v2.html", current_user=session.get("username"))

    @app.get("/v2/tools")
    def v2_tools():
        if not app.config["STUDYAGENT_AUTH_ENABLED"]:
            return redirect("/")
        return render_template("tool_calls.html", current_user=session.get("username"))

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
        latest = controller.latest_proposal(session_id)
        typed_confirm = (
            latest is not None
            and latest.status == "proposed"
            and _is_explicit_confirmation(message)
        )

        try:
            if typed_confirm:
                try:
                    result = _with_conn(
                        lambda conn: controller.confirm(session_id, latest.proposal_id, conn)
                    )
                except ToolError:
                    result = _with_conn(
                        lambda conn: controller.chat(session_id, message, conn)
                    )
            else:
                result = _with_conn(
                    lambda conn: controller.chat(session_id, message, conn)
                )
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
            result = _with_conn(
                lambda conn: controller.confirm(session_id, proposal_id, conn)
            )
        except ToolError as exc:
            return jsonify({"ok": False, "error": exc.to_error()}), 400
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
        view = controller.get_proposal(proposal_id)
        if view is None or view.get("session_id") != session_id:
            return jsonify({"ok": False, "error": "提案不存在"}), 400
        if view.get("status") != "confirmed":
            return jsonify({"ok": False, "error": "只有已确认的提案可以继续创建"}), 400

        try:
            result = _with_conn(
                lambda conn: controller.execute(session_id, proposal_id, conn)
            )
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
            result = _with_conn(
                lambda conn: controller.reject(session_id, proposal_id, conn)
            )
        except ToolError as exc:
            return jsonify({"ok": False, "error": exc.to_error()}), 400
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

    @app.after_request
    def no_store_for_app_pages(response):
        # v2 页面内联 CSS/JS，避免浏览器缓存旧模板导致布局修复不生效。
        if request.path in {"/", "/v2", "/v2/tools", "/login", "/register"} or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


if __name__ == "__main__":
    flask_app = create_app()
    flask_app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=False,
    )
