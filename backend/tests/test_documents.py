"""Step 5a-1：模板 seed、简历投影、文档创建的回归测试。

这些用例锁定三件事：内置模板一定存在且已发布（0021 起模板墙为 9 套参考项目版式）；
投影只读确认闸门内的版本且缺失模块为空；create_document 在 draft/未发布模板/
错误归属时拒绝，避免为非法请求留下孤儿文档记录。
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
    """场景：迁移在临时库建好模板种子；预期发布中的模板墙为 9 套参考项目版式。

    0014/0018 的旧 6 套行保留（历史文档复现用）但 0021 起不再发布；0021 追加 9 套
    bizblue/open/titlebg/titlebglight/clean/classic/modern/elegant/compact。
    所以模板行 15、版本 18、发布版本 9。
    """
    with SessionLocal() as session:
        templates = session.query(Template).all()
        assert len(templates) == 15
        versions = session.query(TemplateVersion).all()
        assert len(versions) == 18
        listed = list_published_templates(session)
        assert len(listed) == 9
        assert [row["layout"] for row in listed] == [
            "bizblue", "open", "titlebg", "titlebglight", "clean", "classic", "modern", "elegant", "compact",
        ]
        # 发布中的每个模板只出现一次，且都是 v1。
        assert sorted(row["number"] for row in listed) == [1] * 9


def test_project_resume_groups_confirmed_items():
    version = _confirmed_version()
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        projected = project_resume(row)

    assert projected["basics"]["name"] == "张明"
    # 契约 v2 §2：contact 由字段配置拼成「标签：值」，顺序 phone→email→city→years→age；
    # title 有独立副标题槽不参与 contact；age/years 默认不展示，因此只剩 email/city。
    # 2026-11-03 起新建默认只展示姓名/意向/邮箱/电话，所在城市默认隐藏；这里没有显式 fields。
    assert projected["basics"]["contact"] == "邮箱：z@example.com"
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
    # 0021 起旧 6 套模板下架，改用参考项目第一套「经典模板」的版本。
    reference_version_id = "00000000-0000-4000-8000-000000000027"
    with SessionLocal() as session:
        # margin_mm 是前端文档工作室新增的版式参数，必须原样落库给 Worker 渲染用。
        document = create_document(session, "local-owner", version["id"], reference_version_id, {"font_size": 10.5, "margin_mm": 20})
        assert document.status == "queued"
        assert document.page_count is None
        assert document.options == {"font_size": 10.5, "margin_mm": 20}
        assert session.query(Document).filter_by(id=document.id).one().template_version_id == reference_version_id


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