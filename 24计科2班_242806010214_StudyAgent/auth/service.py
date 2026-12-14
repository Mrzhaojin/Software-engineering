from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash


class AuthError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AuthIdentity:
    user_id: int
    tenant_id: int
    username: str


USERNAME_RE = re.compile(r"^[\w.\-\u4e00-\u9fff]{2,32}$")


class AuthService:
    """邀请码注册 / 登录；个人租户与 User/Membership 在同一事务创建。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def register(self, invite_code: str, username: str, password: str) -> AuthIdentity:
        invite_code = (invite_code or "").strip()
        username = (username or "").strip()
        if not USERNAME_RE.match(username):
            raise AuthError("INVALID_USERNAME", "用户名需为 2–32 位字母/数字/中文/._-")
        if len(password or "") < 8:
            raise AuthError("WEAK_PASSWORD", "密码至少 8 位")

        conn = self._conn
        try:
            conn.execute("BEGIN IMMEDIATE")
            invite = conn.execute(
                "SELECT code, max_uses, used_count, expires_at, disabled FROM invite_codes WHERE code = ?",
                (invite_code,),
            ).fetchone()
            if invite is None:
                raise AuthError("INVALID_INVITE", "邀请码不存在")
            _, max_uses, used_count, expires_at, disabled = invite
            if disabled:
                raise AuthError("INVITE_DISABLED", "邀请码已停用")
            if expires_at and expires_at < self._now():
                raise AuthError("INVITE_EXPIRED", "邀请码已过期")
            if used_count >= max_uses:
                raise AuthError("INVITE_EXHAUSTED", "邀请码次数已用完")
            if conn.execute("SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone():
                raise AuthError("USERNAME_TAKEN", "用户名已存在")

            tenant_id = conn.execute(
                "INSERT INTO tenants(name) VALUES (?)",
                (f"{username} 的工作区",),
            ).lastrowid
            user_id = conn.execute(
                "INSERT INTO users(tenant_id, username, password_hash) VALUES (?, ?, ?)",
                (tenant_id, username, generate_password_hash(password)),
            ).lastrowid
            conn.execute(
                "INSERT INTO memberships(tenant_id, user_id, role) VALUES (?, ?, 'owner')",
                (tenant_id, user_id),
            )
            conn.execute("UPDATE invite_codes SET used_count = used_count + 1 WHERE code = ?", (invite_code,))
            conn.commit()
        except AuthError:
            conn.rollback()
            raise
        except sqlite3.IntegrityError:
            conn.rollback()
            raise AuthError("CONFLICT", "用户名或邀请码冲突") from None
        except sqlite3.Error:
            conn.rollback()
            raise
        return AuthIdentity(user_id=user_id, tenant_id=tenant_id, username=username)

    def login(self, username: str, password: str) -> AuthIdentity:
        username = (username or "").strip()
        row = self._conn.execute(
            "SELECT user_id, tenant_id, username, password_hash FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
        if row is None or not check_password_hash(row[3], password or ""):
            raise AuthError("INVALID_CREDENTIALS", "用户名或密码错误")
        return AuthIdentity(user_id=row[0], tenant_id=row[1], username=row[2])

    def create_invite(self, *, max_uses: int = 1, expires_at: str | None = None) -> str:
        import secrets

        code = "INV-" + secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper()
        self._conn.execute(
            "INSERT INTO invite_codes(code, max_uses, used_count, expires_at) VALUES (?, ?, 0, ?)",
            (code, max(1, int(max_uses)), expires_at),
        )
        self._conn.commit()
        return code
