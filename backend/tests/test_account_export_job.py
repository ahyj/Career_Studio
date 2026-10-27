"""异步账号导出：任务创建、状态、服务生成 ZIP、下载权限。"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Task, User
from app.services.account import export_account_to_task

client = TestClient(app)


def test_async_export_job_lifecycle():
    # AUTH_DISABLED 的 current_user 是合成对象；异步 Worker 需要真实 users 行才能读取账号元数据。
    with SessionLocal() as session:
        if session.get(User, "local-owner") is None:
            session.add(User(id="local-owner", username="local-owner-test", password_hash="x", role="admin"))
            session.commit()
    created = client.post("/api/account/export-jobs")
    assert created.status_code == 200, created.text
    job = created.json()
    assert job["status"] == "queued"
    assert client.get(f"/api/account/export-jobs/{job['id']}").json()["status"] == "queued"
    assert client.get(f"/api/account/export-jobs/{job['id']}/download").status_code == 404

    with SessionLocal() as session:
        task = session.get(Task, job["id"])
        assert task is not None and task.kind == "account_export"
        export_account_to_task(session, task)
        task.status = "succeeded"
        task.result = {"filename": "career-studio-export.zip"}
        session.commit()

    downloaded = client.get(f"/api/account/export-jobs/{job['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content.startswith(b"PK")
    assert "career-studio-export.zip" in downloaded.headers["content-disposition"]
