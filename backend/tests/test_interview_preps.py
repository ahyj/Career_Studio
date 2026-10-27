"""V1.5 FUT-12 面试准备：生成/编辑/归属隔离/版本门禁/迁移往返。

覆盖验收点：
- 生成 draft，5–8 个中文问题；STAR 字段只复述已确认事实，无事实留空并 need_fact；
- 每个 evidence_id 必须是该投递固定版本里的真实简历条目/岗位要求；
- 用户可编辑 draft 的问题/缺口，非法证据 400，非 draft 拒绝；
- owner 隔离：别人的投递/面试准备一律 404；
- 简历或岗位版本非 confirmed 时 400，且不落库；
- 迁移 0017 可升级/可回滚（只在临时库执行）。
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
from app.models import Application, InterviewPrep, Job, JobVersion, Resume, ResumeVersion
from app.services.interview_preps import (
    generate_interview_prep,
    get_interview_prep,
    serialize_interview_prep,
    update_interview_prep,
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
    resume = _confirmed_resume("面试准备简历", [
        {"item_type": "basics", "data": {"name": "李雷", "title": "后端工程师"}},
        {"item_type": "experience", "data": {"organization": "示例科技", "title": "后端工程师", "bullets": ["负责订单服务重构"]}},
        {"item_type": "skill", "data": {"skills": ["Python", "SQL"]}},
    ])
    job = _confirmed_job("高级后端工程师", [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
        {"category": "skill", "text": "SQL", "weight": 2, "required": False, "position": 1},
    ])
    return resume, job, _application(resume["id"], job["id"])


def test_generate_interview_prep_questions_star_and_evidence():
    """场景：confirmed 简历 + 岗位生成；预期 5–8 问，STAR 只用事实，证据 ID 全部真实。"""
    resume, job, application = _sample_application()
    response = client.post(f"/api/applications/{application['id']}/interview-preps")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["status"] == "draft"
    assert body["application_id"] == application["id"]
    assert body["job_version_id"] == job["id"] and body["resume_version_id"] == resume["id"]
    assert 5 <= len(body["questions"]) <= 8

    item_ids = {item["id"] for item in resume["items"]}
    requirement_ids = {item["id"] for item in job["requirements"]}
    allowed = item_ids | requirement_ids
    used_items, used_requirements = set(), set()
    for question in body["questions"]:
        assert question["question"].strip()
        assert set(question["star"]) == {"situation", "task", "action", "result"}
        assert isinstance(question["need_fact"], bool)
        # 用户标注默认由 need_fact 推导，不是 AI 结论。
        assert question["practice_status"] in {"todo", "need_fact"}
        assert (question["practice_status"] == "need_fact") == question["need_fact"]
        assert set(question["evidence_ids"]) <= allowed
        used_items |= set(question["evidence_ids"]) & item_ids
        used_requirements |= set(question["evidence_ids"]) & requirement_ids
    # 既引用了简历事实，也引用了岗位要求，证明两类来源都真实落到问题上。
    assert used_items and used_requirements

    # 样例经历没有 result 字段：STAR 的 result 必须留空并标记需补事实，不能编造结果。
    experience = next(q for q in body["questions"] if q["star"]["situation"] == "在示例科技担任后端工程师")
    assert experience["star"]["result"] == ""
    assert experience["need_fact"] is True
    assert experience["star"]["action"] == "负责订单服务重构"

    # weaknesses 只写事实缺口，不预测面试结果。
    assert body["weaknesses"] and all(isinstance(item, str) for item in body["weaknesses"])
    assert all(("补充" in item or "需" in item) for item in body["weaknesses"])
    assert all("通过" not in item and "录取" not in item for item in body["weaknesses"])

    listed = client.get(f"/api/applications/{application['id']}/interview-preps")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()][0] == body["id"]
    assert client.get(f"/api/interview-preps/{body['id']}").json()["id"] == body["id"]


def test_generate_interview_prep_without_facts_pads_to_minimum():
    """场景：简历没有可成句的条目；预期仍给 5 个通用问题，证据为空、全部需补事实。"""
    resume = _confirmed_resume("空简历", [
        {"item_type": "other", "data": {"text": "无法归类的内容"}},
    ])
    job = _confirmed_job("通用岗位", [
        {"category": "skill", "text": "沟通", "weight": 1, "required": True, "position": 0},
    ])
    application = _application(resume["id"], job["id"])

    response = client.post(f"/api/applications/{application['id']}/interview-preps")
    assert response.status_code == 200, response.text
    body = response.json()
    assert 5 <= len(body["questions"]) <= 8
    # 岗位要求仍可引用真实 requirement ID；没有简历事实的问题证据为空。
    assert any(question["evidence_ids"] for question in body["questions"])
    assert all(question["need_fact"] for question in body["questions"])
    assert all(question["star"]["result"] == "" for question in body["questions"])


def test_update_draft_questions_and_weaknesses():
    """场景：编辑 draft；预期可改问题/缺口，非法证据 400，非 draft 拒绝。"""
    resume, job, application = _sample_application()
    created = client.post(f"/api/applications/{application['id']}/interview-preps").json()
    prep_id = created["id"]

    question = {
        "question": "请讲一次你主导的订单服务重构。",
        "evidence_ids": [resume["items"][1]["id"], job["requirements"][0]["id"]],
        "star": {
            "situation": "在示例科技担任后端工程师",
            "task": "降低订单服务故障率",
            "action": "负责订单服务重构",
            "result": "",
        },
        "need_fact": True,
        # 用户可把问题标为“不会”；PATCH 后 GET 必须保留，不能被重新生成覆盖。
        "practice_status": "cannot",
    }
    patched = client.patch(
        f"/api/interview-preps/{prep_id}",
        json={"questions": [question], "weaknesses": ["需要补充真实结果"]},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["questions"][0]["question"] == question["question"]
    assert patched.json()["questions"][0]["practice_status"] == "cannot"
    assert patched.json()["weaknesses"] == ["需要补充真实结果"]
    assert client.get(f"/api/interview-preps/{prep_id}").json()["questions"][0]["practice_status"] == "cannot"

    bad = client.patch(
        f"/api/interview-preps/{prep_id}",
        json={"questions": [{"question": "伪造证据", "evidence_ids": ["not-a-real-item"]}]},
    )
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "invalid_evidence"

    # 模拟历史/异常数据里的非 draft 状态：编辑必须拒绝。
    with SessionLocal() as session:
        row = session.get(InterviewPrep, prep_id)
        row.status = "confirmed"
        session.commit()
    rejected = client.patch(f"/api/interview-preps/{prep_id}", json={"weaknesses": ["改不了"]})
    assert rejected.status_code == 400
    assert rejected.json()["detail"]["code"] == "interview_prep_not_draft"


def test_interview_prep_owner_isolation():
    """场景：跨 owner 读取/编辑/生成；预期一律 404，不泄露存在性。"""
    _resume, _job, application = _sample_application()
    created = client.post(f"/api/applications/{application['id']}/interview-preps").json()

    with SessionLocal() as session:
        assert get_interview_prep(session, "other-owner", created["id"]) is None
        try:
            update_interview_prep(session, "other-owner", created["id"], weaknesses=["越权"])
        except ValueError as exc:
            assert str(exc) == "interview_prep_not_found"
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

    assert client.post(f"/api/applications/{foreign_id}/interview-preps").status_code == 404
    assert client.get(f"/api/applications/{foreign_id}/interview-preps").status_code == 404
    assert client.get("/api/interview-preps/not-exist").status_code == 404


def test_generate_interview_prep_rejects_non_confirmed_versions():
    """场景：投递引用 draft 版本；预期 400，且不产生面试准备行。"""
    with SessionLocal() as session:
        job = Job(owner_id="local-owner", title="草稿岗位")
        resume = Resume(owner_id="local-owner", title="草稿简历")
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

    response = client.post(f"/api/applications/{application_id}/interview-preps")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "confirmed_version_required"
    with SessionLocal() as session:
        assert session.query(InterviewPrep).filter_by(application_id=application_id).count() == 0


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


def test_interview_preps_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    """场景：空库升到 0017 再回滚到 0016；预期表随迁移出现/消失且可再次升级。"""
    url = f"sqlite:///{(tmp_path / 'interview-prep-migration.db').as_posix()}"
    # alembic/env.py 以 DATABASE_URL 为准，必须在执行迁移前覆盖。
    monkeypatch.setenv("DATABASE_URL", url)
    config = _migration_config(url)

    command.upgrade(config, "0017")
    assert "interview_preps" in _tables(url)

    command.downgrade(config, "0016")
    assert "interview_preps" not in _tables(url)

    command.upgrade(config, "head")
    assert "interview_preps" in _tables(url)


# ===== Dify 可选接入（A9 / interview_v1）=====

def _configure_interview(monkeypatch):
    """把 interview workflow 配成“已就绪”，用于测试已配置分支。"""
    monkeypatch.setattr(settings, "dify_interview_api_key", "test-key-not-real")
    monkeypatch.setattr(settings, "dify_interview_version", "interview-2026-10")
    monkeypatch.setattr(settings, "dify_interview_published", True)
    monkeypatch.setattr(settings, "dify_interview_evaluated", True)


def _unconfigure_interview(monkeypatch):
    """显式置空 interview workflow，保证“未配置”用例不依赖外部 shell。"""
    monkeypatch.setattr(settings, "dify_interview_api_key", "")
    monkeypatch.setattr(settings, "dify_interview_version", "")
    monkeypatch.setattr(settings, "dify_interview_published", False)
    monkeypatch.setattr(settings, "dify_interview_evaluated", False)


class _FixedClient:
    """返回固定输出的 client 替身，用来覆盖非法 Schema/伪造证据分支。"""

    last_meta = {"model": "fake", "tokens": 0, "engine_run_id": "fake"}

    def __init__(self, result):
        self.result = result

    def run(self, workflow, inputs):
        return self.result


def _generate_via_service(application_id: str, client) -> dict:
    with SessionLocal() as session:
        return serialize_interview_prep(generate_interview_prep(session, "local-owner", application_id, client=client))


def test_interview_prep_uses_mock_dify_when_configured(monkeypatch):
    """场景：interview 配置齐全 + Mock；预期用 AI 问题落库，证据 ID 真实且不标 fallback。"""
    _configure_interview(monkeypatch)
    resume, job, application = _sample_application()

    body = _generate_via_service(application["id"], MockDifyClient())

    assert body["status"] == "draft"
    assert body["warnings"] == []
    assert body["questions"] and all(question["question"].startswith("Mock 问题") for question in body["questions"])
    allowed = {item["id"] for item in resume["items"]} | {item["id"] for item in job["requirements"]}
    for question in body["questions"]:
        assert set(question["evidence_ids"]) <= allowed
        assert set(question["star"]) == {"situation", "task", "action", "result"}
    with SessionLocal() as session:
        stored = session.get(InterviewPrep, body["id"])
        assert stored is not None and stored.status == "draft"
        assert stored.questions == body["questions"]


def test_interview_prep_rejects_fabricated_evidence_and_falls_back(monkeypatch):
    """场景：AI 证据 ID 不在该投递版本；预期拒绝并回退模板，不落伪造证据。"""
    _configure_interview(monkeypatch)
    _resume, _job, application = _sample_application()
    fake = _FixedClient({
        "questions": [
            {
                "question": "伪造证据的问题。",
                "evidence_ids": ["not-a-real-item"],
                "star": {"situation": "", "task": "", "action": "", "result": ""},
                "need_fact": True,
            }
        ],
        "weaknesses": [],
    })

    body = _generate_via_service(application["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    assert all("伪造证据的问题" != question["question"] for question in body["questions"])
    assert 5 <= len(body["questions"]) <= 8


def test_interview_prep_rejects_unknown_ai_field_and_falls_back(monkeypatch):
    """场景：AI 输出多出未知字段；预期严格 Schema 拒绝并回退模板。"""
    _configure_interview(monkeypatch)
    _resume, _job, application = _sample_application()
    fake = _FixedClient({
        "questions": [
            {
                "question": "带额外字段的问题。",
                "evidence_ids": [],
                "star": {"situation": "", "task": "", "action": "", "result": ""},
                "need_fact": True,
                "answer_hint": "不该出现",
            }
        ],
        "weaknesses": [],
    })

    body = _generate_via_service(application["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    assert all("带额外字段的问题" != question["question"] for question in body["questions"])


def test_interview_prep_unconfigured_keeps_deterministic_fallback(monkeypatch):
    """场景：interview 未配置；预期完全不调 Dify，模板仍给 5–8 个问题。"""
    _unconfigure_interview(monkeypatch)
    _resume, _job, application = _sample_application()

    body = _generate_via_service(application["id"], MockDifyClient())

    assert body["warnings"] == ["ai_fallback"]
    assert 5 <= len(body["questions"]) <= 8
    assert all(not question["question"].startswith("Mock 问题") for question in body["questions"])
    assert body["weaknesses"]
