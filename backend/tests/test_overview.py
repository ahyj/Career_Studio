"""Step 7：工作台概览与设置/关于页只读数据的测试。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_meta_exposes_readiness_not_secrets():
    response = client.get("/api/meta")
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Career Studio"
    assert body["user_mode"] == "local-single-user"
    assert body["ai"]["provider"] == "dify"
    assert body["ai"]["source"] == "environment" and body["ai"]["env_only"] is True
    assert body["ai"]["suggest"]["configured"] is False
    assert "privacy" in body and "send_scope" in body["privacy"]
    text = response.text.lower()
    assert "api_key" not in text and "secret" not in text and "token" not in text


def test_overview_counts_and_next_actions():
    empty = client.get("/api/overview").json()
    assert empty["resumes"] >= 0 and empty["applications"] >= 0
    assert {action["key"] for action in empty["next_actions"]} <= {
        "create_resume", "confirm_resume", "create_job", "confirm_job", "run_match", "render_pdf", "create_application"
    }

    resume = client.post("/api/resumes", json={"title": "工作台测试"}).json()
    version = resume["versions"][0]
    client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "张明"}}]},
    )
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "后端", "jd_text": "Python"}).json()
    job_version = job["versions"][0]
    client.put(
        f"/api/job-versions/{job_version['id']}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0}]},
    )
    client.post(f"/api/job-versions/{job_version['id']}/confirm")

    body = client.get("/api/overview").json()
    assert body["resumes"] >= 1
    assert body["confirmed_versions"] >= 1
    assert body["jobs"] >= 1
    assert body["confirmed_job_versions"] >= 1
    assert "recent_applications" in body
    assert isinstance(body["applications_by_status"], dict)
