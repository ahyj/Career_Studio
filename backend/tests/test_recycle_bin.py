"""FUT-06 回收站：软删除、列表过滤、恢复、彻底删除与过期清理。"""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.models import File, FileText, Match, Resume
from app.services import recycle

client = TestClient(app)
CLASSIC_TEMPLATE_ID = "00000000-0000-4000-8000-000000000011"


def _confirmed_resume(title: str = "回收站简历") -> tuple[str, str]:
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "张三"}, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return resume["id"], version["id"]


def _confirmed_job(title: str = "回收站岗位") -> tuple[str, str]:
    job = client.post("/api/jobs", json={"title": title, "jd_text": "Python"}).json()
    version = job["versions"][0]
    saved = client.put(
        f"/api/job-versions/{version['id']}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return job["id"], version["id"]


def test_soft_delete_hides_then_restore_and_purge():
    """场景：简历软删→列表消失→回收站出现→恢复→再删→彻底删除；每步状态正确。"""
    resume_id, _ = _confirmed_resume("软删简历")

    deleted = client.delete(f"/api/resumes/{resume_id}")
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["kind"] == "resume" and body["id"] == resume_id and body["expires_at"]

    assert all(item["id"] != resume_id for item in client.get("/api/resumes").json())
    assert client.get(f"/api/resumes/{resume_id}").status_code == 404
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 404

    bin_rows = client.get("/api/recycle-bin").json()
    assert any(item["kind"] == "resume" and item["id"] == resume_id and item["title"] == "软删简历" for item in bin_rows)

    restored = client.post(f"/api/recycle-bin/resume/{resume_id}/restore")
    assert restored.status_code == 200, restored.text
    assert any(item["id"] == resume_id for item in client.get("/api/resumes").json())

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200
    assert client.post(f"/api/recycle-bin/resume/{resume_id}/purge").status_code == 200
    with SessionLocal() as session:
        assert session.get(Resume, resume_id) is None


def test_job_and_file_soft_delete_are_filtered_from_lists():
    """场景：岗位/文件软删；预期列表与回收站表现一致，文件正文不再可读。"""
    job_id, _ = _confirmed_job("软删岗位")
    assert client.delete(f"/api/jobs/{job_id}").status_code == 200
    assert all(item["id"] != job_id for item in client.get("/api/jobs").json())
    assert client.get(f"/api/jobs/{job_id}/versions").status_code == 404

    upload = client.post("/api/files", headers={"x-filename": "recycle.md"}, content=b"# x")
    assert upload.status_code == 200
    file_id = upload.json()["id"]
    assert client.delete(f"/api/files/{file_id}").status_code == 200
    assert all(item["id"] != file_id for item in client.get("/api/files").json())
    assert client.get(f"/api/files/{file_id}/text").status_code == 404

    kinds = {item["kind"] for item in client.get("/api/recycle-bin").json()}
    assert {"job", "file"} <= kinds


def test_purge_file_removes_text_and_storage():
    """场景：彻底删除文件；预期 file_texts 行与磁盘文件一起消失。"""
    upload = client.post("/api/files", headers={"x-filename": "purge.md"}, content=b"# purge")
    assert upload.status_code == 200
    file_id = upload.json()["id"]
    with SessionLocal() as session:
        storage_key = session.get(File, file_id).storage_key
    path = settings.storage_dir / storage_key
    assert path.exists()

    assert client.delete(f"/api/files/{file_id}").status_code == 200
    assert client.post(f"/api/recycle-bin/file/{file_id}/purge").status_code == 200
    with SessionLocal() as session:
        assert session.get(File, file_id) is None
        assert session.query(FileText).filter_by(file_id=file_id).count() == 0
    assert not path.exists()


def test_purge_rejects_referenced_objects():
    """场景：简历/岗位已被投递引用；预期 purge 返回 400 object_in_use，恢复仍可用。"""
    resume_id, resume_version_id = _confirmed_resume("被投递简历")
    job_id, job_version_id = _confirmed_job("被投递岗位")
    application = client.post(
        "/api/applications",
        json={"job_version_id": job_version_id, "resume_version_id": resume_version_id},
    )
    assert application.status_code == 200, application.text

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200
    rejected = client.post(f"/api/recycle-bin/resume/{resume_id}/purge")
    assert rejected.status_code == 400 and rejected.json()["detail"]["code"] == "object_in_use"
    assert client.post(f"/api/recycle-bin/resume/{resume_id}/restore").status_code == 200

    assert client.delete(f"/api/jobs/{job_id}").status_code == 200
    rejected = client.post(f"/api/recycle-bin/job/{job_id}/purge")
    assert rejected.status_code == 400 and rejected.json()["detail"]["code"] == "object_in_use"
    assert client.post(f"/api/recycle-bin/job/{job_id}/restore").status_code == 200


def test_purge_resume_cascades_derived_matches():
    """场景：删除带匹配报告的简历并 purge；预期派生报告一起清理，不留悬空引用。"""
    resume_id, resume_version_id = _confirmed_resume("带匹配简历")
    _, job_version_id = _confirmed_job("匹配岗位")
    match = client.post("/api/matches", json={"resume_version_id": resume_version_id, "job_version_id": job_version_id})
    assert match.status_code == 200, match.text
    match_id = match.json()["id"]

    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200
    assert client.post(f"/api/recycle-bin/resume/{resume_id}/purge").status_code == 200
    with SessionLocal() as session:
        assert session.get(Match, match_id) is None
    assert client.get(f"/api/matches/{match_id}").status_code == 404


def test_deleted_objects_cannot_be_used_for_new_work():
    """场景：简历进回收站后新建匹配/文档/投递/AI 准备；版本级接口 404，投递 400，恢复后匹配可用。"""
    resume_id, resume_version_id = _confirmed_resume("不可用简历")
    _, job_version_id = _confirmed_job("可用岗位")
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200

    assert client.post("/api/matches", json={"resume_version_id": resume_version_id, "job_version_id": job_version_id}).status_code == 404
    assert client.post(
        f"/api/resume-versions/{resume_version_id}/documents",
        json={"template_version_id": CLASSIC_TEMPLATE_ID},
    ).status_code == 404
    assert client.post(
        "/api/applications",
        json={"job_version_id": job_version_id, "resume_version_id": resume_version_id},
    ).status_code == 400
    preparation = client.post(
        "/api/ai/preparations",
        params={"version_id": resume_version_id},
        json={"item_ids": [], "confirmed": True},
    )
    assert preparation.status_code == 404

    assert client.post(f"/api/recycle-bin/resume/{resume_id}/restore").status_code == 200
    assert client.post("/api/matches", json={"resume_version_id": resume_version_id, "job_version_id": job_version_id}).status_code == 200


def test_recycle_operations_are_owner_scoped():
    """场景：其他 owner 的回收站对象；预期恢复/purge 404，列表不出现。"""
    with SessionLocal() as session:
        other = Resume(owner_id="other-owner", title="别人的简历", deleted_at=datetime.now(timezone.utc))
        session.add(other)
        session.commit()
        other_id = other.id

    assert client.post(f"/api/recycle-bin/resume/{other_id}/restore").status_code == 404
    assert client.post(f"/api/recycle-bin/resume/{other_id}/purge").status_code == 404
    assert all(item["id"] != other_id for item in client.get("/api/recycle-bin").json())


def test_purge_expired_removes_only_after_seven_days():
    """场景：固定时间推进 6 天/8 天；预期 7 天内保留，超过保留期自动清理。"""
    resume_id, _ = _confirmed_resume("过期简历")
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200
    with SessionLocal() as session:
        deleted_at = session.get(Resume, resume_id).deleted_at
        if deleted_at.tzinfo is None:
            deleted_at = deleted_at.replace(tzinfo=timezone.utc)

        assert recycle.purge_expired(session, "local-owner", now=deleted_at + timedelta(days=6)) == 0
        assert session.get(Resume, resume_id) is not None

        assert recycle.purge_expired(session, "local-owner", now=deleted_at + timedelta(days=8)) >= 1
    with SessionLocal() as session:
        assert session.get(Resume, resume_id) is None
