"""V1.5 FUT-11 求职信：生成/编辑/归属隔离/版本门禁/迁移往返。

覆盖验收点：
- 生成 draft，段落来源 ID 必须是该投递版本里的真实条目/要求；
- 用户可分别编辑标题/全文/段落，非法来源 400，非 draft 拒绝；
- owner 隔离：别人的投递/求职信一律 404；
- 简历或岗位版本非 confirmed 时 400，且不落库；
- 迁移 0016 可升级/可回滚（只在临时库执行）。
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.core.config import settings
from app.db.session import SessionLocal
from app.integrations.dify import MockDifyClient
from app.main import app
from app.models import Application, CoverLetter, Job, JobVersion, Resume, ResumeVersion
from app.services import cover_letters as cover_service
from app.services.cover_letters import (
    generate_cover_letter,
    get_cover_letter,
    serialize_cover_letter,
    update_cover_letter,
)

client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _confirmed_resume(title: str, items: list[dict]) -> dict:
    """建一份 confirmed 简历并返回带条目 ID 的版本。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _confirmed_job(title: str, requirements: list[dict]) -> dict:
    """建一份 confirmed 岗位，并把带 ID 的要求一并返回（confirm 接口不回要求）。"""
    job = client.post("/api/jobs", json={"title": title, "jd_text": "负责后端开发"}).json()
    version = job["versions"][0]
    saved = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/job-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return {**confirmed.json(), "requirements": saved.json()["requirements"]}


def _application(resume_version_id: str, job_version_id: str) -> dict:
    response = client.post(
        "/api/applications",
        json={"job_version_id": job_version_id, "resume_version_id": resume_version_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _sample_application() -> tuple[dict, dict, dict]:
    resume = _confirmed_resume("求职信简历", [
        {"item_type": "basics", "data": {"name": "李雷", "title": "后端工程师"}},
        {"item_type": "experience", "data": {"organization": "示例科技", "title": "后端工程师", "bullets": ["负责订单服务重构"]}},
        {"item_type": "skill", "data": {"skills": ["Python", "SQL"]}},
    ])
    job = _confirmed_job("高级后端工程师", [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
        {"category": "skill", "text": "SQL", "weight": 2, "required": False, "position": 1},
    ])
    return resume, job, _application(resume["id"], job["id"])


def test_export_cover_letter_markdown_includes_sources():
    """场景：导出 draft；预期 Markdown 含标题/正文/段落来源，且不改状态。"""
    _resume, _job, application = _sample_application()
    created = client.post(f"/api/applications/{application['id']}/cover-letters").json()
    response = client.get(f"/api/cover-letters/{created['id']}/export.md")
    assert response.status_code == 200
    text = response.content.decode("utf-8")
    assert f"# {created['title']}" in text and "## 段落来源" in text
    assert created["content"] in text


def test_generate_cover_letter_cites_real_sources():
    """场景：confirmed 简历 + 岗位生成；预期 3–5 段且来源 ID 全部真实存在。"""
    resume, job, application = _sample_application()
    response = client.post(f"/api/applications/{application['id']}/cover-letters")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["status"] == "draft"
    assert body["application_id"] == application["id"]
    assert body["job_version_id"] == job["id"] and body["resume_version_id"] == resume["id"]
    assert 3 <= len(body["paragraphs"]) <= 5
    assert body["content"] == "\n\n".join(paragraph["text"] for paragraph in body["paragraphs"])

    item_ids = {item["id"] for item in resume["items"]}
    requirement_ids = {item["id"] for item in job["requirements"]}
    used_items, used_requirements = set(), set()
    for paragraph in body["paragraphs"]:
        assert set(paragraph["source_item_ids"]) <= item_ids
        assert set(paragraph["source_requirement_ids"]) <= requirement_ids
        used_items |= set(paragraph["source_item_ids"])
        used_requirements |= set(paragraph["source_requirement_ids"])
    # 既引用了简历事实，也引用了岗位要求，证明两类来源都真实落到段落上。
    assert used_items and used_requirements
    assert "李雷" in body["content"] and "高级后端工程师" in body["content"]

    listed = client.get(f"/api/applications/{application['id']}/cover-letters")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()][0] == body["id"]
    assert client.get(f"/api/cover-letters/{body['id']}").json()["id"] == body["id"]


def test_generate_without_facts_still_has_application_paragraph():
    """场景：简历只有无法成句的未知条目；预期仍生成问候/申请/结尾，不编造经历。"""
    resume = _confirmed_resume("无事实简历", [
        {"item_type": "other", "data": {"text": "无法归类的内容"}},
    ])
    job = _confirmed_job("通用岗位", [
        {"category": "skill", "text": "沟通", "weight": 1, "required": True, "position": 0},
    ])
    application = _application(resume["id"], job["id"])

    response = client.post(f"/api/applications/{application['id']}/cover-letters")
    assert response.status_code == 200, response.text
    body = response.json()
    assert 3 <= len(body["paragraphs"]) <= 5
    assert all(not paragraph["source_item_ids"] for paragraph in body["paragraphs"])
    assert "申请" in body["content"]


def test_update_draft_title_content_and_paragraphs():
    """场景：编辑 draft；预期可分开改全文/段落，非法来源 400，非 draft 拒绝。"""
    resume, job, application = _sample_application()
    created = client.post(f"/api/applications/{application['id']}/cover-letters").json()
    cover_letter_id = created["id"]

    patched = client.patch(f"/api/cover-letters/{cover_letter_id}", json={"title": "定制标题", "content": "自定义全文"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "定制标题" and patched.json()["content"] == "自定义全文"

    # 只提交段落时，全文按段落重排，保持两者一致。
    paragraph = {
        "text": "自定义第一段。",
        "source_item_ids": [resume["items"][0]["id"]],
        "source_requirement_ids": [job["requirements"][0]["id"]],
    }
    patched = client.patch(f"/api/cover-letters/{cover_letter_id}", json={"paragraphs": [paragraph]})
    assert patched.status_code == 200, patched.text
    assert patched.json()["content"] == "自定义第一段。"

    bad = client.patch(
        f"/api/cover-letters/{cover_letter_id}",
        json={"paragraphs": [{"text": "伪造来源。", "source_item_ids": ["not-a-real-item"]}]},
    )
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "invalid_paragraph_source"

    # 模拟历史/异常数据里的非 draft 状态：编辑必须拒绝。
    with SessionLocal() as session:
        row = session.get(CoverLetter, cover_letter_id)
        row.status = "confirmed"
        session.commit()
    rejected = client.patch(f"/api/cover-letters/{cover_letter_id}", json={"title": "改不了"})
    assert rejected.status_code == 400
    assert rejected.json()["detail"]["code"] == "cover_letter_not_draft"


def test_cover_letter_owner_isolation():
    """场景：跨 owner 读取/编辑/生成；预期一律 404，不泄露存在性。"""
    _resume, _job, application = _sample_application()
    created = client.post(f"/api/applications/{application['id']}/cover-letters").json()

    with SessionLocal() as session:
        assert get_cover_letter(session, "other-owner", created["id"]) is None
        try:
            update_cover_letter(session, "other-owner", created["id"], title="越权")
        except ValueError as exc:
            assert str(exc) == "cover_letter_not_found"
        else:
            raise AssertionError("跨 owner 编辑应被拒绝")

        # 构造别人的投递：API 固定用本地 owner，不能生成/列出。
        job = Job(owner_id="other-owner", title="外部岗位")
        resume = Resume(owner_id="other-owner", title="外部简历")
        # 先 flush 拿到 UUID 主键，再建引用它的版本；默认 id 在 flush 时才生成。
        session.add_all([job, resume])
        session.flush()
        job_version = JobVersion(
            job_id=job.id, owner_id="other-owner", number=1, status="confirmed", title="外部岗位", jd_text="JD"
        )
        resume_version = ResumeVersion(
            resume_id=resume.id, owner_id="other-owner", number=1, status="confirmed", title="外部简历"
        )
        session.add_all([job_version, resume_version])
        session.flush()
        foreign = Application(
            owner_id="other-owner",
            job_id=job.id,
            job_version_id=job_version.id,
            resume_version_id=resume_version.id,
            status="pending",
        )
        session.add(foreign)
        session.commit()
        foreign_id = foreign.id

    assert client.post(f"/api/applications/{foreign_id}/cover-letters").status_code == 404
    assert client.get(f"/api/applications/{foreign_id}/cover-letters").status_code == 404
    assert client.get("/api/cover-letters/not-exist").status_code == 404


def test_generate_rejects_non_confirmed_versions():
    """场景：投递引用 draft 版本；预期 400，且不产生求职信行。"""
    with SessionLocal() as session:
        job = Job(owner_id="local-owner", title="草稿岗位")
        resume = Resume(owner_id="local-owner", title="草稿简历")
        # 先 flush 拿到 UUID 主键，再建引用它的版本；默认 id 在 flush 时才生成。
        session.add_all([job, resume])
        session.flush()
        job_version = JobVersion(
            job_id=job.id, owner_id="local-owner", number=1, status="draft", title="草稿岗位", jd_text="JD"
        )
        resume_version = ResumeVersion(
            resume_id=resume.id, owner_id="local-owner", number=1, status="draft", title="草稿简历"
        )
        session.add_all([job_version, resume_version])
        session.flush()
        application = Application(
            owner_id="local-owner",
            job_id=job.id,
            job_version_id=job_version.id,
            resume_version_id=resume_version.id,
            status="pending",
        )
        session.add(application)
        session.commit()
        application_id = application.id

    response = client.post(f"/api/applications/{application_id}/cover-letters")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "confirmed_version_required"
    with SessionLocal() as session:
        assert session.query(CoverLetter).filter_by(application_id=application_id).count() == 0


def _migration_config(url: str) -> Config:
    """复用项目 alembic 配置，但把 URL 固定到临时库，绝不碰开发库。"""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    config.set_main_option("sqlalchemy.url", url)
    return config


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_cover_letters_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    """场景：空库升到 0016 再回滚到 0015；预期表随迁移出现/消失且可再次升级。"""
    url = f"sqlite:///{(tmp_path / 'cover-letter-migration.db').as_posix()}"
    # alembic/env.py 以 DATABASE_URL 为准，必须在执行迁移前覆盖。
    monkeypatch.setenv("DATABASE_URL", url)
    config = _migration_config(url)

    command.upgrade(config, "0016")
    assert "cover_letters" in _tables(url)

    command.downgrade(config, "0015")
    assert "cover_letters" not in _tables(url)

    command.upgrade(config, "head")
    assert "cover_letters" in _tables(url)


# ===== Dify 可选接入（A10 / cover_v1）=====

def _configure_cover(monkeypatch):
    """把 cover workflow 配成“已就绪”，用于测试已配置分支。"""
    monkeypatch.setattr(settings, "dify_cover_api_key", "test-key-not-real")
    monkeypatch.setattr(settings, "dify_cover_version", "cover-2026-10")
    monkeypatch.setattr(settings, "dify_cover_published", True)
    monkeypatch.setattr(settings, "dify_cover_evaluated", True)


def _unconfigure_cover(monkeypatch):
    """显式置空 cover workflow，避免本地 .env 让“未配置”用例走别的分支。"""
    monkeypatch.setattr(settings, "dify_cover_api_key", "")
    monkeypatch.setattr(settings, "dify_cover_version", "")
    monkeypatch.setattr(settings, "dify_cover_published", False)
    monkeypatch.setattr(settings, "dify_cover_evaluated", False)


class _FixedClient:
    """返回固定输出的 client 替身，用来覆盖非法 Schema/伪造来源分支。"""

    last_meta = {"model": "fake", "tokens": 0, "engine_run_id": "fake"}

    def __init__(self, result):
        self.result = result

    def run(self, workflow, inputs):
        return self.result


def _generate_via_service(application_id: str, client) -> dict:
    with SessionLocal() as session:
        return serialize_cover_letter(generate_cover_letter(session, "local-owner", application_id, client=client))


def test_cover_letter_falls_back_when_content_audit_blocks(monkeypatch):
    """场景：A6-CONTENT 判定 blocked；预期丢弃 AI 段落、回退模板并保留审计原因。"""
    _configure_cover(monkeypatch)
    monkeypatch.setattr(cover_service, "audit_content", lambda *args, **kwargs: ("blocked", ["出现无来源事实"]))
    _resume, _job, application = _sample_application()

    body = _generate_via_service(application["id"], MockDifyClient())

    assert "出现无来源事实" in body["warnings"]
    assert "ai_fallback" in body["warnings"]
    assert body["paragraphs"][0]["text"] == "尊敬的招聘负责人："
    assert all("Mock" not in paragraph["text"] for paragraph in body["paragraphs"])


def test_cover_letter_uses_mock_dify_when_configured(monkeypatch):
    """场景：cover 配置齐全 + Mock；预期用 AI 段落落库，来源真实且不标 fallback。"""
    _configure_cover(monkeypatch)
    resume, job, application = _sample_application()

    body = _generate_via_service(application["id"], MockDifyClient())

    assert body["status"] == "draft"
    assert body["warnings"] == ["Mock 输出，仅用于流程测试"]
    assert any(paragraph["text"].startswith("Mock 求职信") for paragraph in body["paragraphs"])
    assert body["content"] == "\n\n".join(paragraph["text"] for paragraph in body["paragraphs"])
    item_ids = {item["id"] for item in resume["items"]}
    requirement_ids = {item["id"] for item in job["requirements"]}
    for paragraph in body["paragraphs"]:
        assert set(paragraph["source_item_ids"]) <= item_ids
        assert set(paragraph["source_requirement_ids"]) <= requirement_ids
    with SessionLocal() as session:
        stored = session.get(CoverLetter, body["id"])
        assert stored is not None and stored.status == "draft"
        assert stored.paragraphs == body["paragraphs"]


def test_cover_letter_rejects_fabricated_source_and_falls_back(monkeypatch):
    """场景：AI 段落引用不存在的条目 ID；预期拒绝并回退模板，不落伪造正文。"""
    _configure_cover(monkeypatch)
    _resume, _job, application = _sample_application()
    fake = _FixedClient({
        "paragraphs": [{"text": "伪造来源的段落。", "source_item_ids": ["not-a-real-item"], "source_requirement_ids": []}],
        "caveats": [],
    })

    body = _generate_via_service(application["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    assert "伪造来源的段落" not in body["content"]
    # 回退后仍是可编辑模板：问候段 + 申请段 + 结尾。
    assert body["paragraphs"][0]["text"] == "尊敬的招聘负责人："
    assert len(body["paragraphs"]) >= 3


def test_cover_letter_rejects_unknown_ai_field_and_falls_back(monkeypatch):
    """场景：AI 输出多出未知字段；预期严格 Schema 拒绝并回退模板。"""
    _configure_cover(monkeypatch)
    _resume, _job, application = _sample_application()
    fake = _FixedClient({
        "paragraphs": [{"text": "带额外字段的段落。", "source_item_ids": [], "source_requirement_ids": [], "source_url": "https://x"}],
        "caveats": [],
    })

    body = _generate_via_service(application["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    assert "带额外字段的段落" not in body["content"]


def test_cover_letter_unconfigured_keeps_deterministic_fallback(monkeypatch):
    """场景：cover 未配置；预期完全不调 Dify，模板输出与原有契约一致。"""
    _unconfigure_cover(monkeypatch)
    _resume, _job, application = _sample_application()

    body = _generate_via_service(application["id"], MockDifyClient())

    assert body["warnings"] == ["ai_fallback"]
    assert 3 <= len(body["paragraphs"]) <= 5
    assert body["paragraphs"][0]["text"] == "尊敬的招聘负责人："
    assert body["content"].endswith("并补充您需要的信息。")
    assert "Mock 求职信" not in body["content"]
