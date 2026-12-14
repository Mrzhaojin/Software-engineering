from __future__ import annotations

import pytest

from app import create_app
from db.migrate import migrate


@pytest.fixture()
def migrated_db(db_path):
    migrate(db_path, username="legacy", password="legacy-pass", invite_code="INV-WEB")
    return db_path


@pytest.fixture()
def auth_app(monkeypatch, migrated_db):
    monkeypatch.setenv("STUDYAGENT_AUTH_ENABLED", "1")
    monkeypatch.setenv("STUDYAGENT_SECRET_KEY", "test-secret-key")
    return create_app(db_path=migrated_db)


def test_auth_guard_and_register_login_logout(auth_app):
    client = auth_app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}

    resp = client.get("/")

    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]
    assert client.get("/api/auth/me").status_code == 401

    page = client.get("/login")
    assert page.status_code == 200
    assert b"\xe7\x99\xbb\xe5\xbd\x95" in page.data

    registered = client.post("/api/auth/register", headers=headers, json={"invite_code": "INV-WEB", "username": "webuser", "password": "password123"})
    assert registered.status_code == 200
    assert registered.get_json()["ok"] is True
    assert registered.get_json()["identity"]["username"] == "webuser"
    # 新用户默认获得演示待办
    seeded = client.get("/api/v2/tasks").get_json()
    assert seeded["count"] == 4

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["identity"]["username"] == "webuser"
    root = client.get("/")
    assert root.status_code == 302 and root.headers["Location"].endswith("/v2")
    assert client.get("/v2").status_code == 200

    logged_out = client.post("/api/auth/logout", headers=headers)
    assert logged_out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_auth_login_rejects_wrong_password(auth_app):
    client = auth_app.test_client()
    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    bad = client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "wrong"})
    assert bad.status_code == 401
    good = client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"})
    assert good.status_code == 200

def test_csrf_required_and_login_rate_limited(auth_app):
    client = auth_app.test_client()
    # 没有 CSRF token 的 POST 被拒绝
    assert client.post("/api/auth/login", json={"username": "x", "password": "y"}).status_code == 403

    csrf = client.get("/api/auth/csrf").get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    for _ in range(8):
        assert client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "wrong"}).status_code == 401
    limited = client.post("/api/auth/login", headers=headers, json={"username": "legacy", "password": "legacy-pass"})
    assert limited.status_code == 429