"""V1.1 认证/会话/角色与 owner 隔离测试。"""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)


def _register(username: str, password: str = "password123"):
    return client.post("/api/auth/register", json={"username": username, "password": password})


def test_register_login_me_logout_and_owner_isolation(monkeypatch):
    """注册/登录/Cookie/me/logout 可用；两个用户互相看不到数据。"""
    monkeypatch.setattr(settings, "auth_disabled", False)
    admin = _register("authadmin", "password123")
    assert admin.status_code == 200, admin.text
    assert admin.json()["role"] in {"admin", "user"}

    anonymous = client.get("/api/resumes")
    assert anonymous.status_code == 401

    login = client.post("/api/auth/login", json={"username": "authadmin", "password": "password123"})
    assert login.status_code == 200, login.text
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "authadmin"
    created = client.post("/api/resumes", json={"title": "admin 的简历"})
    assert created.status_code == 200, created.text
    resume_id = created.json()["id"]

    user_client = TestClient(app)
    assert _register("authuser", "password456").status_code == 200
    assert user_client.post("/api/auth/login", json={"username": "authuser", "password": "password456"}).status_code == 200
    assert user_client.get(f"/api/resumes/{resume_id}").status_code == 404
    assert user_client.get("/api/resumes").status_code == 200
    assert user_client.get("/api/resumes").json() == []

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/resumes").status_code == 401


def test_login_rate_limit_and_change_password(monkeypatch):
    monkeypatch.setattr(settings, "auth_disabled", False)
    _register("ratelimit", "password123")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "ratelimit", "password": "wrongpass"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ratelimit", "password": "wrongpass"}).status_code == 429

    from app.services.auth import _LOGIN_FAILURES
    _LOGIN_FAILURES.clear()
    assert client.post("/api/auth/login", json={"username": "ratelimit", "password": "password123"}).status_code == 200
    changed = client.post("/api/auth/change-password", json={"old_password": "password123", "new_password": "newpassword456"})
    assert changed.status_code == 200
    assert client.post("/api/auth/login", json={"username": "ratelimit", "password": "password123"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ratelimit", "password": "newpassword456"}).status_code == 200
