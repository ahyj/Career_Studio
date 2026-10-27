"""FUT-07 数据导出（ZIP）与注销账号。"""
import io
import json
import zipfile

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.models import File, Resume, User, UserSession
from app.services.auth import PASSWORD_HASH

client = TestClient(app)
PASSWORD = "password123"


def _create_user(user_id: str, username: str, role: str = "user") -> None:
    """直接建号，避免公开注册的“首个账号变 admin”影响其它用例。"""
    with SessionLocal() as session:
        session.add(User(id=user_id, username=username, password_hash=PASSWORD_HASH.hash(PASSWORD), role=role))
        session.commit()


def _login(username: str, password: str = PASSWORD) -> int:
    return client.post("/api/auth/login", json={"username": username, "password": password}).status_code


def _auth(monkeypatch, user_id: str, username: str, role: str = "user") -> None:
    monkeypatch.setattr(settings, "auth_disabled", False)
    _create_user(user_id, username, role)
    assert _login(username) == 200


def test_export_zip_contains_json_and_uploaded_file_without_secrets(monkeypatch):
    """场景：导出账号数据；预期 ZIP 含 export.json 与文件，且不含密钥/内部路径。"""
    _auth(monkeypatch, "export-user", "exportuser")
    resume = client.post("/api/resumes", json={"title": "导出简历"}).json()
    job = client.post("/api/jobs", json={"title": "导出岗位", "jd_text": "Python"}).json()
    upload = client.post("/api/files", headers={"x-filename": "export.md"}, content=b"# export")
    assert upload.status_code == 200
    file_id = upload.json()["id"]

    response = client.get("/api/account/export")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/zip")
    assert 'filename="career-studio-export.zip"' in response.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert "export.json" in names
        assert any(name.startswith("files/") for name in names)
        text = archive.read("export.json").decode("utf-8")

    data = json.loads(text)
    assert data["account"]["username"] == "exportuser"
    assert any(item["id"] == resume["id"] for item in data["resumes"])
    assert any(item["id"] == job["id"] for item in data["jobs"])
    assert any(item["id"] == file_id for item in data["files"])
    # 不导出内部存储键、密码哈希、环境文件。
    assert "storage_key" not in text and "password_hash" not in text and ".env" not in text
    assert all("storage_key" not in name for name in names)


def test_delete_account_requires_password_and_confirm_text(monkeypatch):
    """场景：密码错误或确认文字不符；预期 400，账号与数据保持不变。"""
    _auth(monkeypatch, "guard-user", "deleteguard")
    assert client.request("DELETE", "/api/account", json={"password": "wrongpass", "confirm": "注销账号"}).status_code == 400
    assert client.request("DELETE", "/api/account", json={"password": PASSWORD, "confirm": "删除账号"}).status_code == 400
    assert client.get("/api/auth/me").status_code == 200
    with SessionLocal() as session:
        assert session.get(User, "guard-user") is not None


def test_delete_account_clears_data_files_and_sessions(monkeypatch):
    """场景：确认注销；预期旧 Cookie 失效、登录失败、业务数据/文件/会话清空。"""
    _auth(monkeypatch, "delete-user", "deleteuser")
    client.post("/api/resumes", json={"title": "将被删除"})
    upload = client.post("/api/files", headers={"x-filename": "gone.md"}, content=b"# gone")
    assert upload.status_code == 200
    with SessionLocal() as session:
        storage_key = session.get(File, upload.json()["id"]).storage_key
    path = settings.storage_dir / storage_key
    assert path.exists()

    response = client.request("DELETE", "/api/account", json={"password": PASSWORD, "confirm": "注销账号"})
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "account_deleted"}

    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/resumes").status_code == 401
    assert _login("deleteuser") == 401
    with SessionLocal() as session:
        assert session.get(User, "delete-user") is None
        assert session.query(Resume).filter_by(owner_id="delete-user").count() == 0
        assert session.query(UserSession).filter_by(user_id="delete-user").count() == 0
    assert not path.exists()


def test_admin_account_can_be_deleted_and_register_works_after(monkeypatch):
    """场景：admin 注销后再注册；预期 admin 允许注销，注销后系统仍可注册新账号。"""
    _auth(monkeypatch, "admin-delete", "admindelete", role="admin")
    assert client.get("/api/auth/me").json()["role"] == "admin"

    response = client.request("DELETE", "/api/account", json={"password": PASSWORD, "confirm": "注销账号"})
    assert response.status_code == 200, response.text

    registered = client.post("/api/auth/register", json={"username": "afterdelete", "password": PASSWORD})
    assert registered.status_code == 200, registered.text
