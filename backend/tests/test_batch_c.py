"""V1.1 Batch C：通知、回收站、导出、注销。使用临时 SQLite。"""
import io
import zipfile

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import File, Notification, Resume, User, UserSession
from app.services.account import delete_account, export_account
from app.services.auth import register
from app.services.notifications import create_notification
from app.services.recycle import soft_delete

client = TestClient(app)


def _resume(title: str = "C 简历") -> str:
    return client.post("/api/resumes", json={"title": title}).json()["id"]


def test_notifications_create_and_mark_read():
    with SessionLocal() as session:
        row = create_notification(session, "local-owner", "task_succeeded", "任务完成：extract_file", None)
        session.commit()
        nid = row.id
    listed = client.get("/api/notifications")
    assert listed.status_code == 200
    assert any(item["id"] == nid for item in listed.json())
    assert client.post(f"/api/notifications/{nid}/read").status_code == 200
    assert client.post("/api/notifications/read-all").status_code == 200


def test_recycle_soft_delete_restore_and_purge():
    rid = _resume("回收站简历")
    deleted = client.delete(f"/api/resumes/{rid}")
    assert deleted.status_code == 200, deleted.text
    assert all(item["id"] != rid for item in client.get("/api/resumes").json())
    items = client.get("/api/recycle-bin").json()
    assert any(item["kind"] == "resume" and item["id"] == rid for item in items)
    assert client.post(f"/api/recycle-bin/resume/{rid}/restore").status_code == 200
    assert any(item["id"] == rid for item in client.get("/api/resumes").json())
    client.delete(f"/api/resumes/{rid}")
    purged = client.post(f"/api/recycle-bin/resume/{rid}/purge")
    assert purged.status_code == 200, purged.text
    assert all(item["id"] != rid for item in client.get("/api/recycle-bin").json())


def test_file_recycle_and_account_export_zip():
    uploaded = client.post("/api/files", content=b"# C file", headers={"x-filename": "c.md"})
    assert uploaded.status_code == 200, uploaded.text
    fid = uploaded.json()["id"]
    assert client.delete(f"/api/files/{fid}").status_code == 200
    assert all(item["id"] != fid for item in client.get("/api/files").json())
    exported = client.get("/api/account/export")
    assert exported.status_code == 200 and exported.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        assert "export.json" in archive.namelist()
        assert ".env" not in "\n".join(archive.namelist())


def test_account_delete_removes_user_data_and_sessions():
    with SessionLocal() as session:
        user = register(session, "delete-me", "password123")
        session.add(Resume(owner_id=user.id, title="待删"))
        session.add(UserSession(user_id=user.id, token_hash="x" * 64, expires_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc)))
        session.commit()
        uid = user.id
        delete_account(session, user, "password123", "注销账号")
    with SessionLocal() as session:
        assert session.get(User, uid) is None
        assert session.query(Resume).filter_by(owner_id=uid).count() == 0
        assert session.query(UserSession).filter_by(user_id=uid).count() == 0
