"""Step 5a-2：模板渲染、PDF 预览/生成、Worker 落库与下载的回归测试。

浏览器使用系统 Edge/Chrome（Chromium 内核）；若两者都不可用，PDF 用例跳过并
在报告里说明，避免把“本机没浏览器”误判为渲染逻辑失败。
"""
from fastapi.testclient import TestClient
from playwright.sync_api import Error as PlaywrightError

import pytest
import sys

from app.db.session import SessionLocal
from app.main import app
from app.models import Document, File, ResumeVersion, Task
from app.services.documents import list_published_templates, project_resume
from app.services.render import render_html

# PDF 用例依赖系统 Edge/Chrome（Playwright Chromium 下载在受限网络下不可用）；
# Linux CI 无浏览器时整模块跳过，后端其余测试不受影响。
if sys.platform != "win32":
    pytest.skip("PDF 浏览器用例仅在本机 Windows（Edge/Chrome）运行", allow_module_level=True)

client = TestClient(app)
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"
COMPACT_VERSION_ID = "00000000-0000-4000-8000-000000000035"


def _confirmed_version(title: str = "PDF 测试") -> dict:
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    items = [
        {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com"}, "position": 0},
        {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
        {"item_type": "experience", "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统，延迟下降 70%。", "主导分库方案。"]}, "position": 2},
        {"item_type": "project", "data": {"name": "任务平台", "period": "2023", "tech": ["FastAPI", "PostgreSQL"], "text": "设计任务租约与重试。"}, "position": 3},
        {"item_type": "skills", "data": {"skills": ["Python", "FastAPI", "PostgreSQL"]}, "position": 4},
    ]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _template_version() -> str:
    with SessionLocal() as session:
        return list_published_templates(session)[0]["version_id"]


def test_render_html_escapes_resume_text():
    """简历里的 HTML/脚本必须被 Jinja 转义，不能进入模板结构。"""
    version = _confirmed_version("转义测试")
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        row.items[0].data = {"name": "<script>alert(1)</script>", "title": "后端"}
        session.add(row.items[0])
        session.commit()
        from app.models import TemplateVersion

        template_version = session.query(TemplateVersion).filter_by(id=CLASSIC_VERSION_ID).one()
        html = render_html(row, template_version)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_preview_pdf_is_rendered_without_document_row():
    version = _confirmed_version("预览测试")
    template_version = _template_version()
    with SessionLocal() as session:
        before = session.query(Document).count()

    response = client.get(f"/api/resume-versions/{version['id']}/preview.pdf", params={"template_version_id": template_version})

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")
    assert int(response.headers["x-page-count"]) >= 1
    with SessionLocal() as session:
        assert session.query(Document).count() == before


def test_preview_rejects_draft_and_unpublished_template():
    draft = client.post("/api/resumes", json={"title": "draft"}).json()["versions"][0]
    assert client.get(f"/api/resume-versions/{draft['id']}/preview.pdf").status_code == 400

    resume = client.post("/api/resumes", json={"title": "未发布"}).json()["versions"][0]
    saved = client.put(f"/api/resume-versions/{resume['id']}/items", json={"revision": resume["revision"], "items": [{"item_type": "basics", "data": {"name": "A"}}]})
    assert saved.status_code == 200
    assert client.post(f"/api/resume-versions/{resume['id']}/confirm").status_code == 200
    assert client.get(f"/api/resume-versions/{resume['id']}/preview.pdf", params={"template_version_id": "not-a-template"}).status_code == 400


def test_document_worker_generates_pdf_and_download_is_authorized():
    version = _confirmed_version("生成测试")
    template_version = _template_version()
    with SessionLocal() as session:
        # 清掉其它用例可能遗留的 queued 任务，保证 run_once 领取的就是本用例的渲染任务。
        session.query(Task).filter_by(status="queued").update({"status": "cancelled"}, synchronize_session=False)
        session.commit()

    created = client.post(f"/api/resume-versions/{version['id']}/documents", json={"template_version_id": template_version, "options": {"font_size": 10.5}})
    assert created.status_code == 200, created.text
    document_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    from app.tasks.worker import run_once

    assert run_once() is True
    detail = client.get(f"/api/documents/{document_id}").json()
    assert detail["status"] == "ready"
    assert detail["page_count"] >= 1

    download = client.get(f"/api/documents/{document_id}/pdf")
    assert download.status_code == 200
    assert download.content.startswith(b"%PDF")
    assert download.headers["content-type"].startswith("application/pdf")

    with SessionLocal() as session:
        document = session.query(Document).filter_by(id=document_id).one()
        assert document.file_id is not None
        file_row = session.get(File, document.file_id)
        assert file_row.mime_type == "application/pdf"
        assert file_row.size > 1000
        # ready 后再次渲染必须幂等：不生成第二个文件，也不改 page_count。
        from app.services.render import render_document

        render_document(session, document)
        assert session.query(File).filter_by(id=document.file_id).one().id == file_row.id


def test_document_create_and_download_reject_invalid_state():
    version = _confirmed_version("状态测试")
    template_version = _template_version()
    created = client.post(f"/api/resume-versions/{version['id']}/documents", json={"template_version_id": template_version}).json()
    document_id = created["id"]
    assert client.get(f"/api/documents/{document_id}/pdf").status_code == 409
    assert client.get("/api/documents/not-exist").status_code == 404


def test_long_resume_preview_reports_multiple_pages():
    """长内容必须真实分页：页数提示依赖这个实际渲染结果，不是前端估算。"""
    resume = client.post("/api/resumes", json={"title": "长简历"}).json()
    version = resume["versions"][0]
    bullets = [f"第 {index} 条：负责交易系统稳定性、性能优化与跨团队协作，持续交付可衡量的业务价值。" for index in range(1, 46)]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={
            "revision": version["revision"],
            "items": [
                {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师"}, "position": 0},
                {"item_type": "experience", "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": bullets}, "position": 1},
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    response = client.get(
        f"/api/resume-versions/{version['id']}/preview.pdf",
        params={"template_version_id": _template_version()},
    )
    assert response.status_code == 200, response.text
    assert int(response.headers["x-page-count"]) >= 2


def test_compact_template_preview_fits_one_to_two_pages():
    """场景：常规长度简历用「紧凑实用」预览；预期真实分页落在 1–2 页内。

    锁定“紧凑但不溢出”的验收线；若模板/字号改动导致超页，这里会先失败。
    """
    version = _confirmed_version("紧凑模板预览")
    response = client.get(
        f"/api/resume-versions/{version['id']}/preview.pdf",
        params={"template_version_id": COMPACT_VERSION_ID},
    )
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    assert 1 <= int(response.headers["x-page-count"]) <= 2


def test_render_options_apply_font_size_to_html_and_preview():
    version = _confirmed_version("字号测试")
    with SessionLocal() as session:
        from app.models import TemplateVersion

        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        template_version = session.query(TemplateVersion).filter_by(id=CLASSIC_VERSION_ID).one()
        html = render_html(row, template_version, {"font_size": 12})
        assert "font-size:12.0pt" in html

    preview = client.get(
        f"/api/resume-versions/{version['id']}/preview.pdf",
        params={"template_version_id": _template_version(), "font_size": 12},
    )
    assert preview.status_code == 200
    assert int(preview.headers["x-page-count"]) >= 1
