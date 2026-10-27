"""V1.1 P0 收口：OCR 校正文本 → draft 简历；匹配报告 PDF 导出。"""
import io

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import FileText, Resume, ResumeVersion
from app.services import match_pdf

client = TestClient(app)
PDF = b"%PDF-1.4\n% test\n"
OCR_TEXT = """张三
后端工程师
13800138000 zhangsan@example.com
个人优势
五年 Python 后端经验。
工作经历
某某科技 后端工程师 2020.01-2024.01
1. 负责订单服务。
项目经历
订单系统 2021.01-2022.01
1. 主导核心模块。
教育经历
某某大学 本科 计算机
技能
Python、FastAPI、PostgreSQL
"""


def _upload_pdf() -> str:
    response = client.post("/api/files", content=PDF, headers={"x-filename": "resume.pdf"})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _ocr_row(fid: str, text: str = OCR_TEXT) -> None:
    with SessionLocal() as session:
        session.add(FileText(file_id=fid, owner_id="local-owner", kind="ocr", text=text, status="succeeded"))
        session.commit()


def test_resume_draft_creates_only_draft_from_ocr():
    fid = _upload_pdf()
    _ocr_row(fid)
    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["item_count"] >= 1 and body["warnings"]
    with SessionLocal() as session:
        resume = session.get(Resume, body["resume_id"])
        version = session.get(ResumeVersion, body["version_id"])
        assert resume is not None and version.status == "draft"
        assert version.resume_id == resume.id
        assert len(version.items) == body["item_count"]


def test_resume_draft_empty_text_does_not_create_resume():
    fid = _upload_pdf()
    _ocr_row(fid, "   ")
    response = client.post(f"/api/files/{fid}/resume-draft")
    assert response.status_code == 400
    with SessionLocal() as session:
        assert session.query(Resume).filter_by(title="resume").count() == 0


def test_match_pdf_endpoint_returns_pdf(monkeypatch):
    # 用 Mock 隔离浏览器，只验证路由/权限/下载头；真实浏览器 smoke 另行执行。
    monkeypatch.setattr(match_pdf, "html_to_pdf", lambda html, margin_mm=16: (b"%PDF-1.7 mock", 1, "mock"))
    resume = client.post("/api/resumes", json={"title": "PDF 报告简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年经验"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "PDF 报告岗位", "jd_text": "Python"}).json()
    jv = job["versions"][0]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
    ]})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    match = client.post("/api/matches", json={"resume_version_id": version["id"], "job_version_id": jv["id"]}).json()
    response = client.get(f"/api/matches/{match['id']}/export.pdf")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")
    assert response.headers["content-type"].startswith("application/pdf")
    assert "match-report.pdf" in response.headers["content-disposition"]
