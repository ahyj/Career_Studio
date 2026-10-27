"""AI 对比摘要：Mock 服务/路由契约测试（不调用真实 Dify）。"""
from fastapi.testclient import TestClient

from app.main import app
from app.integrations.dify import MockDifyClient
from app.services import compare_summary as summary_service

client = TestClient(app)


def _confirmed_pair():
    resume = client.post("/api/resumes", json={"title": "AI 摘要简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年后端经验"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "AI 摘要岗位", "jd_text": "Python"}).json()
    jv = job["versions"][0]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
    ]})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    first = client.post("/api/matches", json={"resume_version_id": version["id"], "job_version_id": jv["id"]}).json()
    second = client.post("/api/matches", json={"resume_version_id": version["id"], "job_version_id": jv["id"]}).json()
    return first["id"], second["id"]


def test_compare_summary_with_mock(monkeypatch):
    first, second = _confirmed_pair()
    monkeypatch.setattr(summary_service, "configured_client", lambda: MockDifyClient())
    response = client.post("/api/matches/compare-summary", json={"ids": [first, second]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"] and body["priorities"]
    assert body["workflow_version"]
    assert all(item["match_id"] in {first, second} for item in body["priorities"])
