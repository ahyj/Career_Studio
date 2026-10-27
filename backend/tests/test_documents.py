"""Step 5a-1：模板 seed、简历投影、文档创建的回归测试。

这些用例锁定三件事：三套内置模板一定存在且已发布；投影只读 confirmed 且
缺失模块为空；create_document 在 draft/未发布模板/错误归属时拒绝，避免为
非法请求留下孤儿文档记录。
"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Document, ResumeVersion, Template, TemplateVersion
from app.services.documents import create_document, list_published_templates, project_resume

CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"
client = TestClient(app)


def _confirmed_version() -> dict:
    """通过公开 API 创建并确认一个含 basics/经历/项目/技能的简历版本。"""
    resume = client.post("/api/resumes", json={"title": "文档测试"}).json()
    version = resume["versions"][0]
    items = [
        {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com"}, "position": 0},
        {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
        {"item_type": "experience", "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统", "降低延迟"]}, "position": 2},
        {"item_type": "project", "data": {"name": "任务平台", "period": "2023", "tech": ["FastAPI", "PostgreSQL"], "text": "设计任务租约"}, "position": 3},
        {"item_type": "skills", "data": {"skills": ["Python", "FastAPI"]}, "position": 4},
    ]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def test_migration_seeds_published_templates():
    """场景：迁移在临时库建好三套内置模板；预期全部已发布且可被列出。

    0014 只追加“技术紧凑版”，原有经典/现代两套的名称与布局保持不变。
    """
    with SessionLocal() as session:
        templates = session.query(Template).order_by(Template.name).all()
        assert {row.name for row in templates} == {"经典单栏", "现代双栏", "技术紧凑版"}
        versions = session.query(TemplateVersion).all()
        assert len(versions) == 3
        assert {row.layout for row in versions} == {"single_column", "two_column", "compact"}
        assert all(row.published for row in versions)
        listed = list_published_templates(session)
        assert len(listed) == 3
        assert {row["version_id"] for row in listed} == {row.id for row in versions}


def test_project_resume_groups_confirmed_items():
    version = _confirmed_version()
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        projected = project_resume(row)

    assert projected["basics"]["name"] == "张明"
    assert projected["basics"]["contact"] == "上海 · z@example.com"
    assert projected["sections"]["summary"] == "五年的后端开发经验。"
    assert projected["sections"]["experience"][0]["organization"] == "示例科技"
    assert projected["sections"]["experience"][0]["bullets"] == ["重构订单系统", "降低延迟"]
    assert projected["sections"]["projects"][0]["tech"] == "FastAPI、PostgreSQL"
    assert projected["sections"]["projects"][0]["bullets"] == ["设计任务租约"]
    assert projected["sections"]["education"] == []
    assert projected["sections"]["skills"] == ["Python", "FastAPI"]
    assert projected["meta"]["version_id"] == version["id"]


def test_project_resume_rejects_draft():
    resume = client.post("/api/resumes", json={"title": "草稿"}).json()
    version = resume["versions"][0]
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        try:
            project_resume(row)
            raise AssertionError("draft 版本不应允许投影")
        except ValueError as error:
            assert str(error) == "confirmed_version_required"


def test_create_document_queues_for_confirmed_version():
    version = _confirmed_version()
    with SessionLocal() as session:
        document = create_document(session, "local-owner", version["id"], CLASSIC_VERSION_ID, {"font_size": 10.5})
        assert document.status == "queued"
        assert document.page_count is None
        assert document.options == {"font_size": 10.5}
        assert session.query(Document).filter_by(id=document.id).one().template_version_id == CLASSIC_VERSION_ID


def test_create_document_rejects_draft_and_unpublished_template():
    draft = client.post("/api/resumes", json={"title": "draft"}).json()["versions"][0]
    with SessionLocal() as session:
        try:
            create_document(session, "local-owner", draft["id"], CLASSIC_VERSION_ID)
            raise AssertionError("draft 版本不应生成文档")
        except ValueError as error:
            assert str(error) == "confirmed_version_required"

        template = Template(name="未发布模板")
        version = TemplateVersion(id="00000000-0000-4000-8000-000000000099", template=template, number=1, layout="single_column", html="<html></html>", css="", published=False)
        session.add_all([template, version])
        session.commit()
        confirmed = _confirmed_version()
        try:
            create_document(session, "local-owner", confirmed["id"], version.id)
            raise AssertionError("未发布模板不应被选择")
        except ValueError as error:
            assert str(error) == "template_not_published"


def test_create_document_rejects_foreign_owner():
    version = _confirmed_version()
    with SessionLocal() as session:
        try:
            create_document(session, "other-owner", version["id"], CLASSIC_VERSION_ID)
            raise AssertionError("非归属版本不应生成文档")
        except ValueError as error:
            assert str(error) == "version_not_found"