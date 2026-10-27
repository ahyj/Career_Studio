"""V1.5 FUT-14：批量岗位导入与批量匹配。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _confirm_job(version_id: str):
    client.put(f"/api/job-versions/{version_id}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
    ]})
    assert client.post(f"/api/job-versions/{version_id}/confirm").status_code == 200


def _confirmed_resume() -> str:
    resume = client.post("/api/resumes", json={"title": "批量简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "Python 五年"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    return version["id"]


def test_batch_jobs_creates_drafts_and_reports_failures():
    response = client.post("/api/jobs/batch", json={"jobs": [
        {"title": "批量岗位 A", "jd_text": "Python"},
        {"title": "批量岗位 B", "jd_text": "FastAPI"},
    ]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2 and len(body["created"]) == 2
    assert not body["failed"]


def test_batch_matches_confirmed_jobs():
    resume_version_id = _confirmed_resume()
    created = client.post("/api/jobs/batch", json={"jobs": [
        {"title": "批量匹配 A", "jd_text": "Python"},
        {"title": "批量匹配 B", "jd_text": "Python"},
    ]}).json()["created"]
    for item in created:
        _confirm_job(item["version_id"])
    response = client.post("/api/matches/batch", json={
        "resume_version_id": resume_version_id,
        "job_version_ids": [item["version_id"] for item in created],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2 and len(body["matches"]) == 2
    assert not body["failed"]


def test_batch_size_limit():
    assert client.post("/api/jobs/batch", json={"jobs": []}).status_code == 422
