"""V1.1 Batch B：岗位版本历史 / 匹配对比 / 简历 diff / Markdown 导出。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _confirmed_job() -> tuple[str, str]:
    job = client.post("/api/jobs", json={"title": "B 岗位", "jd_text": "熟悉 Python 与 PostgreSQL"}).json()
    version_id = job["versions"][0]["id"]
    client.put(f"/api/job-versions/{version_id}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "source_quote": "Python", "position": 0},
        {"category": "skill", "text": "PostgreSQL", "weight": 2, "required": False, "source_quote": "PostgreSQL", "position": 1},
    ]})
    assert client.post(f"/api/job-versions/{version_id}/confirm").status_code == 200
    return job["id"], version_id


def _confirmed_resume() -> tuple[str, str]:
    resume = client.post("/api/resumes", json={"title": "B 简历"}).json()
    version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年后端经验。"}},
        {"item_type": "project", "data": {"text": "订单系统重构。"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    return resume["id"], version["id"]


def test_job_version_history_create_and_diff():
    job_id, v1 = _confirmed_job()
    new = client.post(f"/api/jobs/{job_id}/versions", json={"from_version_id": v1})
    assert new.status_code == 200, new.text
    body = new.json()
    assert body["number"] == 2 and body["status"] == "draft" and body["requirements_count"] == 2
    assert client.post(f"/api/jobs/{job_id}/versions", json={"from_version_id": v1}).status_code == 400

    versions = client.get(f"/api/jobs/{job_id}/versions")
    assert versions.status_code == 200 and [item["number"] for item in versions.json()] == [1, 2]

    # 改新版本要求，diff 应出现 changed/added/removed
    client.put(f"/api/job-versions/{body['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 5, "required": True, "source_quote": "Python", "position": 0},
        {"category": "skill", "text": "Docker", "weight": 1, "required": False, "source_quote": "Docker", "position": 1},
    ]})
    diff = client.get(f"/api/job-versions/{v1}/diff/{body['id']}")
    assert diff.status_code == 200, diff.text
    payload = diff.json()
    assert payload["requirements"]["changed"]
    assert payload["requirements"]["added"][0]["text"] == "Docker"
    assert payload["requirements"]["removed"][0]["text"] == "PostgreSQL"


def test_match_compare_export_and_resume_diff():
    job_id, job_v = _confirmed_job()
    resume_id, resume_v = _confirmed_resume()
    match1 = client.post("/api/matches", json={"resume_version_id": resume_v, "job_version_id": job_v})
    match2 = client.post("/api/matches", json={"resume_version_id": resume_v, "job_version_id": job_v})
    assert match1.status_code == 200 and match2.status_code == 200

    comparison = client.get(f"/api/matches/compare?ids={match1.json()['id']},{match2.json()['id']}")
    assert comparison.status_code == 200, comparison.text
    payload = comparison.json()
    assert len(payload["matches"]) == 2 and len(payload["metrics"]) == 2
    assert payload["note"]

    exported = client.get(f"/api/matches/{match1.json()['id']}/export.md")
    assert exported.status_code == 200
    assert "text/markdown" in exported.headers["content-type"]
    assert "# 匹配报告" in exported.text and "总分" in exported.text

    restored = client.post(f"/api/resume-versions/{resume_v}/restore").json()
    client.put(f"/api/resume-versions/{restored['id']}/items", json={"revision": restored["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年后端经验，带过 3 人小组。"}},
        {"item_type": "education", "data": {"text": "本科"}},
    ]})
    diff = client.get(f"/api/resume-versions/{resume_v}/diff/{restored['id']}")
    assert diff.status_code == 200, diff.text
    data = diff.json()
    assert data["added"] and data["removed"] and data["changed"]
