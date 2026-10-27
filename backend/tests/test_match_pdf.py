"""FUT-04 匹配报告 PDF 导出（docs/05 §3.4「PDF/Markdown」）。

覆盖：Windows 有浏览器时 200/%PDF/match-report.pdf；不存在/越权 404；
渲染失败固定 500 match_pdf_failed；导出只读，不改原报告。
Linux 无浏览器时仅跳过真正渲染的用例，404/500 仍运行。
"""
import sys

import pytest
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Job, JobRequirement, JobVersion, Resume, ResumeVersion
from app.services.matching import create_match

client = TestClient(app)
# 与 test_documents_render.py 相同：PDF 浏览器用例只在本机 Windows 跑。
PDF_BROWSER = pytest.mark.skipif(
    sys.platform != "win32",
    reason="PDF 浏览器用例仅在本机 Windows（Edge/Chrome）运行",
)


def _confirmed_resume(items):
    resume = client.post("/api/resumes", json={"title": "主简历"}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return resume, version


def _confirmed_job(title, requirements):
    job = client.post("/api/jobs", json={"title": title, "jd_text": "JD"}).json()
    version = job["versions"][0]
    written = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert written.status_code == 200, written.text
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return version


def _match():
    _, resume_version = _confirmed_resume([
        {"item_type": "project", "data": {"text": "熟练 Python 与 FastAPI"}, "position": 0},
    ])
    job_version = _confirmed_job("PDF 导出岗位", [
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
        {"category": "skill", "text": "FastAPI", "weight": 1, "required": False, "position": 1},
    ])
    response = client.post("/api/matches", json={"resume_version_id": resume_version["id"], "job_version_id": job_version["id"]})
    assert response.status_code == 200, response.text
    return response.json()


@PDF_BROWSER
def test_export_match_pdf_returns_downloadable_pdf():
    """场景：已有匹配报告；预期 200、%PDF 附件、1–3 页，且原报告不变。"""
    match = _match()
    response = client.get(f"/api/matches/{match['id']}/export.pdf")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")
    assert 'filename="match-report.pdf"' in response.headers["content-disposition"]
    assert 1 <= int(response.headers["x-page-count"]) <= 3
    assert len(response.content) > 1000
    # 导出只读：报告接口返回内容与导出前一致。
    assert client.get(f"/api/matches/{match['id']}").json() == match


def test_export_match_pdf_missing_and_foreign_404():
    """场景：不存在的 id 与另一个 owner 的报告；预期统一 404 match_not_found。"""
    assert client.get("/api/matches/not-exist/export.pdf").status_code == 404

    with SessionLocal() as session:
        job = Job(owner_id="other-owner", title="外部岗位")
        job_version = JobVersion(job_id=job.id, owner_id="other-owner", number=1, status="confirmed", title="外部岗位", jd_text="JD")
        job_version.requirements = [JobRequirement(owner_id="other-owner", category="skill", text="Python", weight=1, required=True, position=0)]
        job.versions = [job_version]
        resume = Resume(owner_id="other-owner", title="外部简历")
        resume_version = ResumeVersion(resume_id=resume.id, owner_id="other-owner", number=1, status="confirmed", title="外部简历")
        resume.versions = [resume_version]
        session.add_all([job, resume])
        session.commit()
        foreign_match = create_match(session, "other-owner", resume_version.id, job_version.id)
        foreign_match_id = foreign_match.id

    response = client.get(f"/api/matches/{foreign_match_id}/export.pdf")
    assert response.status_code == 404, response.text
    assert response.json()["detail"]["code"] == "match_not_found"


def test_export_match_pdf_failure_returns_fixed_500(monkeypatch):
    """场景：渲染器抛异常；预期 500 固定错误码，不暴露内部堆栈。"""
    match = _match()

    from app.services import match_pdf

    def boom(*_args, **_kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setattr(match_pdf, "html_to_pdf", boom)
    response = client.get(f"/api/matches/{match['id']}/export.pdf")
    assert response.status_code == 500, response.text
    assert response.json()["detail"]["code"] == "match_pdf_failed"
