from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict, deque

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from auth.service import AuthError, AuthIdentity, AuthService
from db.connection import connect
from db.seed_tenant import seed_tenant_tasks

bp = Blueprint("auth", __name__)
CSRF_HEADER = "X-CSRF-Token"


def _csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(24)
        session["csrf_token"] = token
    return token


def _login_allowed() -> bool:
    attempts = current_app.extensions.setdefault("login_attempts", defaultdict(deque))
    key = request.remote_addr or "unknown"
    now = time.monotonic()
    bucket = attempts[key]
    while bucket and now - bucket[0] > 300:
        bucket.popleft()
    return len(bucket) < 8


def _record_failure() -> None:
    attempts = current_app.extensions.setdefault("login_attempts", defaultdict(deque))
    attempts[request.remote_addr or "unknown"].append(time.monotonic())


def _clear_failures() -> None:
    current_app.extensions.setdefault("login_attempts", defaultdict(deque)).pop(request.remote_addr or "unknown", None)


def _auth_enabled() -> bool:
    return bool(current_app.config.get("STUDYAGENT_AUTH_ENABLED"))


def _db_path() -> str:
    return str(current_app.config["STUDYAGENT_DB_PATH"])


def _with_auth(callback):
    conn = connect(_db_path())
    try:
        return callback(AuthService(conn))
    finally:
        conn.close()


def _identity_payload(identity: AuthIdentity) -> dict[str, object]:
    return {"user_id": identity.user_id, "tenant_id": identity.tenant_id, "username": identity.username}


def _start_session(identity: AuthIdentity) -> None:
    csrf = session.get("csrf_token")
    session.clear()
    session["user_id"] = identity.user_id
    session["tenant_id"] = identity.tenant_id
    session["username"] = identity.username
    if csrf:
        session["csrf_token"] = csrf
    session.permanent = False


@bp.get("/login")
def login_page():
    if not _auth_enabled():
        return redirect(url_for("index"))
    if session.get("user_id"):
        return redirect(url_for("index"))
    return render_template("login.html", mode="login")


@bp.get("/register")
def register_page():
    if not _auth_enabled():
        return redirect(url_for("index"))
    if session.get("user_id"):
        return redirect(url_for("index"))
    return render_template("login.html", mode="register")


@bp.get("/api/auth/csrf")
def api_csrf():
    return jsonify({"ok": True, "csrf_token": _csrf_token()})


@bp.post("/api/auth/login")
def api_login():
    if not _auth_enabled():
        return jsonify({"ok": False, "error": {"code": "AUTH_DISABLED", "message": "认证未启用"}}), 404
    if not _login_allowed():
        return jsonify({"ok": False, "error": {"code": "RATE_LIMITED", "message": "尝试过于频繁，请 5 分钟后再试"}}), 429
    data = request.get_json(silent=True) or {}
    try:
        identity = _with_auth(lambda auth: auth.login(str(data.get("username") or ""), str(data.get("password") or "")))
    except AuthError as exc:
        _record_failure()
        return jsonify({"ok": False, "error": {"code": exc.code, "message": exc.message}}), 401
    _clear_failures()
    _start_session(identity)
    return jsonify({"ok": True, "identity": _identity_payload(identity)})


@bp.post("/api/auth/register")
def api_register():
    if not _auth_enabled():
        return jsonify({"ok": False, "error": {"code": "AUTH_DISABLED", "message": "认证未启用"}}), 404
    if not _login_allowed():
        return jsonify({"ok": False, "error": {"code": "RATE_LIMITED", "message": "尝试过于频繁，请 5 分钟后再试"}}), 429
    data = request.get_json(silent=True) or {}
    try:
        identity = _with_auth(
            lambda auth: auth.register(
                str(data.get("invite_code") or ""),
                str(data.get("username") or ""),
                str(data.get("password") or ""),
            )
        )
    except AuthError as exc:
        _record_failure()
        return jsonify({"ok": False, "error": {"code": exc.code, "message": exc.message}}), 400
    _clear_failures()
    # 新用户默认获得演示待办（从默认租户复制并刷新截止日）；可关闭。
    if os.getenv("STUDYAGENT_SEED_NEW_TENANT", "1").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            seed_tenant_tasks(_db_path(), identity.username, from_tenant=1, refresh_due=True)
        except Exception:
            current_app.logger.exception("seed demo tasks for new tenant failed")
    _start_session(identity)
    return jsonify({"ok": True, "identity": _identity_payload(identity)})


@bp.post("/api/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/api/auth/me")
def api_me():
    if not session.get("user_id"):
        return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "未登录"}}), 401
    return jsonify({"ok": True, "identity": {"user_id": session["user_id"], "tenant_id": session["tenant_id"], "username": session["username"]}})


def _guard():
    if not _auth_enabled():
        return None
    allowed = {
        "auth.login_page",
        "auth.register_page",
        "auth.api_login",
        "auth.api_register",
        "auth.api_logout",
        "auth.api_me",
        "auth.api_csrf",
        "health",
        "static",
    }
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.path.startswith("/api/"):
        expected = session.get("csrf_token")
        supplied = request.headers.get(CSRF_HEADER) or (request.get_json(silent=True) or {}).get("csrf_token")
        if not expected or not supplied or not secrets.compare_digest(str(expected), str(supplied)):
            return jsonify({"ok": False, "error": {"code": "CSRF_INVALID", "message": "CSRF 校验失败，请刷新页面后重试"}}), 403
    if request.endpoint in allowed or request.path.startswith("/static/"):
        return None
    if not session.get("user_id"):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": {"code": "UNAUTHENTICATED", "message": "请先登录"}}), 401
        return redirect(url_for("auth.login_page", next=request.path))
    return None


def register_auth(app) -> None:
    app.register_blueprint(bp)
    app.before_request(_guard)
