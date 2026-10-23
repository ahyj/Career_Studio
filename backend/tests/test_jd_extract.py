"""WF-02：JD 要求抽取的服务/接口测试（Mock Dify，不访问网络）。"""
import pytest
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.integrations.dify import MockDifyClient
from app.main import app
from app.schemas.jd_extract import JDExtractOutput
from app.services.jd_extract import extract_requirements

client = TestClient(app)


def _draft_job(jd_text: str = "熟悉 Python 与 PostgreSQL") -> str:
    job = client.post("/api/jobs", json={"title": "抽取测试", "jd_text": jd_text}).json()
    return job["versions"][0]["id"]


def test_extract_requirements_with_mock_and_strict_schema():
    job_version_id = _draft_job("熟悉 Python 与 PostgreSQL")
    with SessionLocal() as session:
        output, workflow_version = extract_requirements(session, "local-owner", job_version_id, client=MockDifyClient())
    assert workflow_version
    assert output.requirements[0].text == "Python"
    assert output.requirements[0].source_quote in "熟悉 Python 与 PostgreSQL"
    assert output.warnings


def test_extract_route_uses_mock_via_monkeypatch(monkeypatch):
    job_version_id = _draft_job("熟悉 Python")
    import app.services.jd_extract as service

    monkeypatch.setattr(service, "configured_client", lambda: MockDifyClient())
    response = client.post(f"/api/job-versions/{job_version_id}/extract-requirements")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["requirements"][0]["category"] == "skill"
    assert body["requirements"][0]["needs_review"] is True
    assert "workflow_version" in body


def test_extract_rejects_empty_jd_and_confirmed_job():
    empty = _draft_job("   ")
    response = client.post(f"/api/job-versions/{empty}/extract-requirements")
    assert response.status_code == 400

    confirmed = _draft_job("熟悉 Python")
    client.put(
        f"/api/job-versions/{confirmed}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0}]},
    )
    assert client.post(f"/api/job-versions/{confirmed}/confirm").status_code == 200
    assert client.post(f"/api/job-versions/{confirmed}/extract-requirements").status_code == 400


def test_jd_extract_schema_rejects_unknown_fields_and_bad_category():
    base = {
        "category": "skill",
        "text": "Python",
        "weight": 3,
        "required": True,
        "source_quote": "Python",
        "confidence": "high",
        "needs_review": False,
    }
    JDExtractOutput.model_validate({"requirements": [base], "ambiguities": [], "warnings": []})
    with pytest.raises(Exception):
        JDExtractOutput.model_validate({"requirements": [{**base, "category": "unknown"}], "ambiguities": [], "warnings": []})
    with pytest.raises(Exception):
        JDExtractOutput.model_validate({"requirements": [{**base, "extra": 1}], "ambiguities": [], "warnings": []})
    with pytest.raises(Exception):
        JDExtractOutput.model_validate({"requirements": [{**base, "weight": 6}], "ambiguities": [], "warnings": []})
