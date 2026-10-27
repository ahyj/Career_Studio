"""V1.5 FUT-15：管理员元数据/状态/重置/审计。"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import User
from app.services.auth import PASSWORD_HASH

client = TestClient(app)


def _target() -> str:
    with SessionLocal() as session:
        user = session.query(User).filter_by(username="admin-target").first()
        if user is None:
            user = User(username="admin-target", password_hash=PASSWORD_HASH.hash("password123"), role="user")
            session.add(user); session.commit(); session.refresh(user)
        return user.id


def test_admin_users_metadata_and_status():
    uid = _target()
    listed = client.get("/api/admin/users")
    assert listed.status_code == 200
    row = next(item for item in listed.json() if item["id"] == uid)
    assert "password_hash" not in row
    response = client.patch(f"/api/admin/users/{uid}/status", json={"disabled": True})
    assert response.status_code == 200 and response.json()["disabled"] is True
    assert client.patch(f"/api/admin/users/{uid}/status", json={"disabled": False}).status_code == 200


def test_admin_reset_password_and_audit():
    uid = _target()
    response = client.post(f"/api/admin/users/{uid}/reset-password")
    assert response.status_code == 200
    assert len(response.json()["temporary_password"]) >= 12
    audit = client.get("/api/admin/audit-events")
    assert audit.status_code == 200 and isinstance(audit.json(), list)
    backups = client.get("/api/admin/backups")
    assert backups.status_code == 200 and backups.json()["configured"] is False


def test_admin_cannot_modify_self():
    assert client.patch("/api/admin/users/local-owner/status", json={"disabled": True}).status_code == 400
