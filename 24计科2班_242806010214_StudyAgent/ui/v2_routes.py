from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from typing import Any

from flask import Blueprint, current_app, jsonify, request, session

from auth.context import TenantContext
from db.connection import connect
from db.session_repository import SessionError
from db.v2_repositories import TaskError, TenantTaskRepository
from runtime.persistent_proposals import PersistentProposalStore, ProposalError
from runtime.reminder_scheduler import ReminderScheduler, ReminderSchedulerLoop
from services.notification_service import NotificationError, NotificationService
from services.reminder_commands import ReminderCommandService
from services.reminder_service import ReminderError, ReminderService
from services.session_service import SessionService
from services.task_commands import TaskCommandService
from services.v2_chat import V2ChatService

bp = Blueprint("v2", __name__)

_OP_TO_TOOL = {
    "create": "create_task", "update": "update_task", "reschedule": "reschedule_task",
    "complete": "complete_task", "reopen": "reopen_task", "archive": "archive_task",
    "delete": "delete_task", "set_reminder": "set_reminder",
    "snooze_reminder": "snooze_reminder", "cancel_reminder": "cancel_reminder",
}


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    return value


def _confirm_and_execute(conn, ctx: TenantContext, session_id: str, proposal_id: str) -> dict[str, Any]:
    """确认提案并执行全部未消费条目；多条目返回 {operation, results}。"""
    store = PersistentProposalStore(conn, ctx)
    proposal = store.get(proposal_id)
    if proposal is None or proposal["session_id"] != session_id:
        raise ProposalError("PROPOSAL_NOT_FOUND", "提案不存在")
    service = TaskCommandService(conn, ctx) if proposal["operation"] in TaskCommandService.OPERATIONS else ReminderCommandService(conn, ctx)
    service.confirm(session_id, proposal_id)
    pending = [item for item in proposal["items"] if not item["consumed"]]
    results = [service.execute(proposal_id, item["index"]) for item in pending]
    tool_name = _OP_TO_TOOL.get(proposal["operation"], proposal["operation"])
    for item, row in zip(pending, results):
        conn.execute(
            "INSERT INTO tool_calls(session_id, message_id, name, arguments_json, result_json, status, error_code, duration_ms) "
            "VALUES (?, NULL, ?, ?, ?, 'ok', NULL, 0)",
            (session_id, tool_name, json.dumps(item["payload"], ensure_ascii=False), json.dumps(_jsonable(row), ensure_ascii=False)),
        )
    if len(results) == 1:
        return results[0]
    return {"operation": proposal["operation"], "results": results}


def _execution_reply(result: dict[str, Any]) -> str:
    rows = result.get("results") if isinstance(result.get("results"), list) else [result]
    parts: list[str] = []
    for row in rows:
        task = row.get("task") if isinstance(row, dict) else None
        reminder = row.get("reminder") if isinstance(row, dict) else None
        if task is not None:
            parts.append(f"{task.title}（任务 #{task.task_id}，截止 {task.due_at}）")
        elif reminder is not None:
            parts.append(f"提醒 #{reminder.reminder_id}")
        elif isinstance(row, dict) and row.get("deleted"):
            parts.append(f"已删除任务 #{row.get('task_id')}")
    return "已确认并执行：" + "；".join(parts) + "。" if parts else "已确认并执行提案。"


def start_reminder_loop(db_path: str, *, interval_seconds: float = 60.0) -> ReminderSchedulerLoop:
    """启动站内提醒后台扫描；生产由 STUDYAGENT_REMINDER_LOOP=1 开启。"""
    conn = connect(db_path)
    context = TenantContext(1, 1)
    scheduler = ReminderScheduler(conn, NotificationService(conn, context))
    loop = ReminderSchedulerLoop(scheduler, interval_seconds=interval_seconds)
    return loop.start()


def _context() -> TenantContext | None:
    tenant_id = session.get("tenant_id")
    user_id = session.get("user_id")
    if not tenant_id or not user_id:
        return None
    return TenantContext(int(tenant_id), int(user_id))


def _conn():
    return connect(current_app.config["STUDYAGENT_DB_PATH"])


def _error(exc: Exception, status: int = 400):
    if isinstance(exc, (TaskError, ProposalError, SessionError, ReminderError, NotificationError)):
        return jsonify({"ok": False, "error": {"code": exc.code, "message": exc.message}}), status
    raise exc


@bp.get("/api/v2/tasks")
def list_tasks():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        repo = TenantTaskRepository(conn, ctx)
        items = repo.list(status=request.args.get("status"), course=request.args.get("course"))
        return jsonify({"ok": True, "items": [asdict(item) for item in items], "count": len(items)})
    finally:
        conn.close()


@bp.get("/api/v2/tasks/<int:task_id>")
def task_detail(task_id: int):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        task = TenantTaskRepository(conn, ctx).get(task_id)
        return jsonify({"ok": True, "task": asdict(task)})
    except Exception as exc:
        return _error(exc, 404)
    finally:
        conn.close()


@bp.post("/api/v2/proposals/<proposal_id>/confirm")
def confirm_proposal(proposal_id: str):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    session_id = str(data.get("session_id") or "").strip()
    if not session_id:
        return jsonify({"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "缺少 session_id"}}), 400
    conn = _conn()
    try:
        result = _confirm_and_execute(conn, ctx, session_id, proposal_id)
        return jsonify({"ok": True, "result": _jsonable(result)})
    except (TaskError, ProposalError, ReminderError) as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.post("/api/v2/proposals/<proposal_id>/reject")
def reject_proposal(proposal_id: str):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    session_id = str(data.get("session_id") or "").strip()
    conn = _conn()
    try:
        result = PersistentProposalStore(conn, ctx).reject(session_id, proposal_id)
        return jsonify({"ok": True, "proposal": result})
    except ProposalError as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.get("/api/v2/proposals/latest")
def latest_proposal():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    session_id = str(request.args.get("session_id") or "").strip()
    if not session_id:
        return jsonify({"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "缺少 session_id"}}), 400
    conn = _conn()
    try:
        proposal = PersistentProposalStore(conn, ctx).latest(session_id)
        return jsonify({"ok": True, "proposal": proposal})
    finally:
        conn.close()

@bp.get("/api/v2/sessions")
def list_sessions():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    include_archived = request.args.get("include_archived", "0").lower() in {"1", "true", "yes"}
    conn = _conn()
    try:
        return jsonify({"ok": True, "items": SessionService(conn, ctx).list_sessions(include_archived=include_archived)})
    finally:
        conn.close()


@bp.post("/api/v2/sessions")
def create_session():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    conn = _conn()
    try:
        created = SessionService(conn, ctx).create_session(str(data.get("title") or "新会话"))
        return jsonify({"ok": True, "session": created})
    except SessionError as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.get("/api/v2/sessions/<session_id>")
def get_session(session_id: str):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        return jsonify({"ok": True, **SessionService(conn, ctx).get_session_with_messages(session_id)})
    except (TaskError, ProposalError, ReminderError) as exc:
        return _error(exc)
    except SessionError as exc:
        return _error(exc, 404)
    finally:
        conn.close()


@bp.patch("/api/v2/sessions/<session_id>")
def update_session(session_id: str):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    conn = _conn()
    try:
        service = SessionService(conn, ctx)
        if "title" in data:
            service.rename(session_id, str(data["title"]))
        if "pinned" in data:
            service.pin(session_id, bool(data["pinned"]))
        if data.get("archived") is True:
            service.archive(session_id)
        if data.get("archived") is False:
            service.unarchive(session_id)
        return jsonify({"ok": True, "session": service.get_session(session_id)})
    except SessionError as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.delete("/api/v2/sessions/<session_id>")
def delete_session(session_id: str):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        return jsonify({"ok": True, **SessionService(conn, ctx).delete(session_id)})
    except SessionError as exc:
        return _error(exc, 404)
    finally:
        conn.close()


@bp.get("/api/v2/reminders")
def list_reminders():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        task_id = request.args.get("task_id", type=int)
        items = ReminderService(conn, ctx).list(task_id)
        return jsonify({"ok": True, "items": [asdict(item) for item in items], "count": len(items)})
    except (ReminderError, TaskError) as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.post("/api/v2/reminders")
def create_reminder():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    conn = _conn()
    try:
        item = ReminderService(conn, ctx).create_for_task(int(data.get("task_id")), str(data.get("remind_at") or ""))
        return jsonify({"ok": True, "reminder": asdict(item)})
    except (ReminderError, TaskError, TypeError, ValueError) as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.post("/api/v2/reminders/<int:reminder_id>/snooze")
def snooze_reminder(reminder_id: int):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    conn = _conn()
    try:
        item = ReminderService(conn, ctx).snooze(reminder_id, int(data.get("minutes") or 10))
        return jsonify({"ok": True, "reminder": asdict(item)})
    except (ReminderError, TypeError, ValueError) as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.post("/api/v2/reminders/<int:reminder_id>/cancel")
def cancel_reminder(reminder_id: int):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        return jsonify({"ok": True, "reminder": asdict(ReminderService(conn, ctx).cancel(reminder_id))})
    except ReminderError as exc:
        return _error(exc)
    finally:
        conn.close()


@bp.get("/api/v2/notifications")
def list_notifications():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        service = NotificationService(conn, ctx)
        unread_only = request.args.get("unread", "0").lower() in {"1", "true", "yes"}
        items = service.list_unread() if unread_only else service.list_all(limit=request.args.get("limit", 50, type=int) or 50)
        return jsonify({"ok": True, "items": [asdict(item) for item in items], "unread": service.unread_count()})
    finally:
        conn.close()


@bp.post("/api/v2/notifications/<int:notification_id>/read")
def read_notification(notification_id: int):
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        item = NotificationService(conn, ctx).mark_read(notification_id)
        return jsonify({"ok": True, "notification": asdict(item)})
    except NotificationError as exc:
        return _error(exc, 404)
    finally:
        conn.close()


@bp.get("/api/v2/notifications/unread-count")
def notification_unread_count():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        return jsonify({"ok": True, "unread": NotificationService(conn, ctx).unread_count()})
    finally:
        conn.close()


@bp.post("/api/v2/reminders/scan")
def scan_reminders():
    """手动触发一次扫描；正式环境可由后台 scheduler loop 周期调用。"""
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    conn = _conn()
    try:
        result = ReminderScheduler(conn, NotificationService(conn, ctx)).scan_due()
        return jsonify({"ok": True, "scan": result})
    finally:
        conn.close()


@bp.post("/api/v2/chat")
def v2_chat():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    data = request.get_json(silent=True) or {}
    session_id = str(data.get("session_id") or "").strip()
    message = str(data.get("message") or "").strip()
    if not session_id or not message:
        return jsonify({"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "session_id 和 message 必填"}}), 400
    if len(message) > 4000:
        return jsonify({"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "消息过长"}}), 400
    conn = _conn()
    try:
        # 用户直接输入“确认”时，等价于确认当前待确认提案，避免 LLM 再生成一个新提案。
        confirm_words = {"确认", "确认执行", "确认创建", "确认添加", "确认提交", "确定"}
        if message.strip() in confirm_words:
            store = PersistentProposalStore(conn, ctx)
            latest = store.latest(session_id)
            if latest is not None and latest["status"] == "proposed":
                executed = _confirm_and_execute(conn, ctx, session_id, latest["proposal_id"])
                reply = _execution_reply(executed)
                SessionService(conn, ctx).append_exchange(session_id, message, reply)
                return jsonify({"ok": True, "reply": reply, "proposal": None, "tool_calls": [], "error": None})
            # 没有可确认提案时，绝不把“确认”再交给 LLM 自由发挥；直接说明未执行。
            if latest is not None and latest["status"] == "expired":
                reply = "当前没有可确认的提案：上一份提案已过期，未执行任何写入。请重新发送删除/修改/创建指令，生成新的确认卡片。"
            else:
                reply = "当前没有待确认的提案，未执行任何写入。请先让 Agent 执行删除/修改/创建等操作，等卡片出现后再点“确认执行”。"
            SessionService(conn, ctx).append_exchange(session_id, message, reply)
            return jsonify({"ok": True, "reply": reply, "proposal": None, "tool_calls": [], "error": "NO_PENDING_PROPOSAL"})
        base_agent = current_app.extensions.get("studyagent", {}).get("agent")
        llm = getattr(base_agent, "llm", None)
        logger = getattr(base_agent, "logger", None)
        result = V2ChatService(conn, ctx, llm, logger=logger).chat(session_id, message)
        return jsonify(result)
    except SessionError as exc:
        return _error(exc, 404)
    finally:
        conn.close()


@bp.get("/api/v2/tool-calls")
def list_tool_calls():
    ctx = _context()
    if ctx is None:
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
    session_id = str(request.args.get("session_id") or "").strip()
    status = str(request.args.get("status") or "").strip()
    limit = max(1, min(request.args.get("limit", 200, type=int) or 200, 300))
    conn = _conn()
    try:
        clauses = ["s.tenant_id=?", "s.user_id=?"]
        params: list[Any] = [ctx.tenant_id, ctx.user_id]
        if session_id:
            clauses.append("tc.session_id=?")
            params.append(session_id)
        if status == "pending":
            clauses.append("tc.error_code='CONFIRMATION_REQUIRED'")
        elif status == "ok":
            clauses.append("tc.status='ok'")
        elif status == "error":
            clauses.append("tc.status='error' AND COALESCE(tc.error_code,'') <> 'CONFIRMATION_REQUIRED'")
        rows = conn.execute(
            "SELECT tc.tool_call_id, tc.session_id, s.title, tc.name, tc.arguments_json, tc.result_json, "
            "tc.status, tc.error_code, tc.duration_ms, tc.created_at "
            "FROM tool_calls tc JOIN sessions s ON s.session_id=tc.session_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY tc.tool_call_id DESC LIMIT ?",
            params + [limit],
        ).fetchall()
        items = [
            {
                "id": row[0], "session_id": row[1], "session_title": row[2], "name": row[3],
                "arguments": json.loads(row[4] or "{}"), "result": json.loads(row[5] or "{}"),
                "status": ("pending" if row[7] == "CONFIRMATION_REQUIRED" else ("ok" if row[6] == "ok" else "error")),
                "raw_status": row[6], "error_code": row[7], "duration_ms": row[8], "created_at": row[9],
            }
            for row in rows
        ]
        return jsonify({"ok": True, "items": items, "count": len(items)})
    finally:
        conn.close()
