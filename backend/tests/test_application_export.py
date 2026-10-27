"""V1.5 FUT-10：投递导出 CSV/XLSX 与版本分组。"""
import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app

client = TestClient(app)


def _application(channel="内推"):
    resume = client.post("/api/resumes", json={"title": "导出简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "导出测试"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "导出岗位", "jd_text": "Python"}).json()
    jv = job["versions"][0]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
    ]})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    created = client.post("/api/applications", json={"job_version_id": jv["id"], "resume_version_id": version["id"], "channel": channel}).json()
    client.post(f"/api/applications/{created['id']}/status", json={"status": "applied"})
    return created


def test_export_csv_contains_metadata_not_notes():
    _application()
    response = client.post("/api/applications/export?format=csv")
    assert response.status_code == 200
    text = response.content.decode("utf-8-sig")
    assert "投递ID" in text and "导出岗位" in text
    assert "notes" not in text.lower()


def test_export_xlsx_is_readable_workbook():
    _application("官网")
    response = client.post("/api/applications/export?format=xlsx")
    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content))
    sheet = workbook.active
    assert sheet.cell(1, 1).value == "投递ID"
    assert sheet.max_row >= 2


def test_stats_has_version_groups():
    body = client.get("/api/applications/stats").json()
    assert isinstance(body["job_versions"], list)
    assert isinstance(body["resume_versions"], list)
    assert any(item["total"] >= 1 for item in body["job_versions"])
