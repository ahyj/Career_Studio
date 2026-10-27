"""V1.5 FUT-13 资料补全：缺口问题/回答生成草稿/空答案/归属隔离/不编造。

覆盖验收点：
- 问题只来自匹配报告的 missing_evidence/unknown，最多 8 条，且读取不写数据；
- 回答复制 confirmed 的可见条目到新 draft 并追加 summary 条目，原 confirmed 不变；
- 空 answers / 空文本 400 profile_answers_empty，且不产生新版本；
- owner 隔离：别人的匹配一律 404；
- 不编造：草稿复制条目的字段与源条目一致，数量 = 可见条目 + 回答数。
"""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.integrations.dify import MockDifyClient
from app.main import app
from app.models import Job, JobVersion, Match, Resume, ResumeItem, ResumeVersion
from app.services import profile_completion

client = TestClient(app)


def _confirmed_resume(title: str, items: list[dict]) -> tuple[str, dict]:
    """建一份 confirmed 简历，返回简历 ID 与确认后的版本（含条目 ID）。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return resume["id"], confirmed.json()


def _confirmed_job(title: str, requirements: list[dict]) -> dict:
    """建一份 confirmed 岗位，返回带要求 ID 的版本（confirm 接口不回要求）。"""
    job = client.post("/api/jobs", json={"title": title, "jd_text": "负责后端开发"}).json()
    version = job["versions"][0]
    saved = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/job-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return {**confirmed.json(), "requirements": saved.json()["requirements"]}


def _match(resume_version_id: str, job_version_id: str) -> dict:
    response = client.post(
        "/api/matches",
        json={"resume_version_id": resume_version_id, "job_version_id": job_version_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _version_count(resume_id: str) -> int:
    """统计某份简历的版本数，用来证明被拒绝的请求没有落库。"""
    with SessionLocal() as session:
        return session.query(ResumeVersion).filter_by(resume_id=resume_id).count()


def test_profile_questions_come_from_gaps_only():
    """场景：报告同时有 matched/missing_evidence/unknown；预期只问后两类，且不写数据。"""
    resume_id, resume_version = _confirmed_resume(
        "资料补全简历",
        [{"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0}],
    )
    job_version = _confirmed_job("资料补全岗位", [
        {"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0},
        {"category": "skill", "text": "Kubernetes", "weight": 2, "required": True, "position": 1},
        {"category": "experience", "text": "跨团队协作经验", "weight": 1, "required": False, "position": 2},
    ])
    match = _match(resume_version["id"], job_version["id"])
    versions_before = _version_count(resume_id)
    with SessionLocal() as session:
        items_before = session.query(ResumeItem).filter_by(version_id=resume_version["id"]).count()

    response = client.get(f"/api/matches/{match['id']}/profile-questions")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["match_id"] == match["id"]
    questions = body["questions"]
    # 只问缺口，matched 的 Python 不出现；顺序与报告一致。
    assert [question["status"] for question in questions] == ["missing_evidence", "unknown"]
    assert questions[0]["requirement_id"] == job_version["requirements"][1]["id"]
    assert questions[0]["requirement_text"] == "Kubernetes"
    assert "Kubernetes" in questions[0]["question"]
    assert "真实经历" in questions[0]["question"]
    # 中立提问：不预设用户已经具备/擅长该要求。
    assert all(
        word not in question["question"]
        for question in questions
        for word in ("擅长", "已经", "你具备")
    )

    # 只读：版本与条目数量都不变。
    assert _version_count(resume_id) == versions_before
    with SessionLocal() as session:
        assert session.query(ResumeItem).filter_by(version_id=resume_version["id"]).count() == items_before


def test_profile_questions_cap_at_eight():
    """场景：报告有 10 个缺口；预期最多返回 8 个问题。"""
    _resume_id, resume_version = _confirmed_resume(
        "缺口上限",
        [{"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0}],
    )
    job_version = _confirmed_job(
        "缺口上限岗位",
        [
            {"category": "skill", "text": f"Requirement{i}", "weight": 1, "required": False, "position": i}
            for i in range(10)
        ],
    )
    match = _match(resume_version["id"], job_version["id"])

    response = client.get(f"/api/matches/{match['id']}/profile-questions")
    assert response.status_code == 200, response.text
    assert len(response.json()["questions"]) == 8


def test_answers_create_draft_without_touching_confirmed():
    """场景：回答两个缺口；预期复制可见条目到新 draft、追加 summary，原 confirmed 不变。"""
    resume_id, resume_version = _confirmed_resume("草稿复制", [
        {"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0},
        {"item_type": "experience", "data": {"organization": "示例科技", "title": "工程师"}, "position": 2},
        {"item_type": "summary", "data": {"text": "隐藏的旧总结"}, "position": 5, "visible": False},
    ])
    job_version = _confirmed_job("草稿复制岗位", [
        {"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0},
        {"category": "skill", "text": "Kubernetes", "weight": 2, "required": True, "position": 1},
    ])
    match = _match(resume_version["id"], job_version["id"])
    source_before = client.get(f"/api/resumes/{resume_id}").json()["versions"][0]

    answers = [
        {"requirement_id": job_version["requirements"][1]["id"], "text": "  负责过 Kubernetes 集群部署  "},
        {"text": "补充一段跨团队协作经历"},
    ]
    response = client.post(f"/api/matches/{match['id']}/profile-draft", json={"answers": answers})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["resume_id"] == resume_id
    assert body["version_id"] != resume_version["id"]
    # 2 条可见条目 + 2 条回答。
    assert body["item_count"] == 4

    versions = {version["id"]: version for version in client.get(f"/api/resumes/{resume_id}").json()["versions"]}
    draft = versions[body["version_id"]]
    source = versions[resume_version["id"]]
    assert draft["status"] == "draft"
    assert draft["number"] == source["number"] + 1
    assert draft["title"] == source["title"]

    visible_source = [item for item in source["items"] if item["visible"]]
    copied = draft["items"][:len(visible_source)]
    assert [(item["item_type"], item["data"], item["position"], item["visible"]) for item in copied] == [
        (item["item_type"], item["data"], item["position"], item["visible"]) for item in visible_source
    ]
    summaries = draft["items"][len(visible_source):]
    assert [item["item_type"] for item in summaries] == ["summary", "summary"]
    assert [item["data"]["text"] for item in summaries] == [
        "负责过 Kubernetes 集群部署",
        "补充一段跨团队协作经历",
    ]
    assert summaries[0]["position"] < summaries[1]["position"]

    # 原 confirmed 版本保持不变：仍是 3 条（含隐藏条目），内容逐字段相同。
    assert source == source_before
    assert len(source["items"]) == 3

    # 已有 draft 时允许再建新 draft，编号继续递增。
    again = client.post(f"/api/matches/{match['id']}/profile-draft", json={"answers": [{"text": "第二次补充"}]})
    assert again.status_code == 200, again.text
    assert again.json()["item_count"] == 3
    versions = client.get(f"/api/resumes/{resume_id}").json()["versions"]
    draft_numbers = sorted(version["number"] for version in versions if version["status"] == "draft")
    assert draft_numbers == [source["number"] + 1, source["number"] + 2]


def test_empty_answers_rejected_without_new_version():
    """场景：空 answers/空文本；预期 400 profile_answers_empty 且不产生新版本。"""
    resume_id, resume_version = _confirmed_resume(
        "空答案",
        [{"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0}],
    )
    job_version = _confirmed_job("空答案岗位", [
        {"category": "skill", "text": "Kubernetes", "weight": 1, "required": True, "position": 0},
    ])
    match = _match(resume_version["id"], job_version["id"])
    versions_before = _version_count(resume_id)

    for payload in (
        {"answers": []},
        {"answers": [{"text": "   "}]},
        {"answers": [{"text": "有效回答"}, {"text": ""}]},
    ):
        response = client.post(f"/api/matches/{match['id']}/profile-draft", json=payload)
        assert response.status_code == 400, response.text
        assert response.json()["detail"]["code"] == "profile_answers_empty"

    assert _version_count(resume_id) == versions_before


def test_profile_completion_owner_isolation():
    """场景：跨 owner 读取/生成；预期一律 404，不泄露存在性。"""
    _resume_id, resume_version = _confirmed_resume(
        "归属隔离",
        [{"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0}],
    )
    job_version = _confirmed_job("归属隔离岗位", [
        {"category": "skill", "text": "Kubernetes", "weight": 1, "required": True, "position": 0},
    ])
    match = _match(resume_version["id"], job_version["id"])

    # 服务层：换 owner 访问同一匹配，必须等价于不存在。
    with SessionLocal() as session:
        for call in (
            lambda: profile_completion.generate_profile_questions(session, "other-owner", match["id"]),
            lambda: profile_completion.create_profile_draft(session, "other-owner", match["id"], [{"text": "越权"}]),
        ):
            try:
                call()
            except ValueError as exc:
                assert str(exc) == "match_not_found"
            else:
                raise AssertionError("跨 owner 访问应被拒绝")

    # API 固定使用本地 owner；直接构造别人的匹配，接口应返回 404。
    with SessionLocal() as session:
        job = Job(owner_id="other-owner", title="外部岗位")
        resume = Resume(owner_id="other-owner", title="外部简历")
        session.add_all([job, resume])
        session.flush()
        foreign_job_version = JobVersion(
            job_id=job.id, owner_id="other-owner", number=1, status="confirmed", title="外部岗位", jd_text="JD"
        )
        foreign_resume_version = ResumeVersion(
            resume_id=resume.id, owner_id="other-owner", number=1, status="confirmed", title="外部简历"
        )
        session.add_all([foreign_job_version, foreign_resume_version])
        session.flush()
        foreign = Match(
            owner_id="other-owner",
            resume_version_id=foreign_resume_version.id,
            job_version_id=foreign_job_version.id,
            rule_version="match_v2",
            hard_status="unknown",
        )
        session.add(foreign)
        session.commit()
        foreign_id = foreign.id

    assert client.get(f"/api/matches/{foreign_id}/profile-questions").status_code == 404
    draft = client.post(f"/api/matches/{foreign_id}/profile-draft", json={"answers": [{"text": "越权"}]})
    assert draft.status_code == 404
    assert client.get("/api/matches/not-exist/profile-questions").status_code == 404


# ===== Dify 可选接入（A4 / profile_v1）=====

def _configure_profile(monkeypatch):
    """把 profile workflow 配成“已就绪”，用于测试已配置分支。"""
    monkeypatch.setattr(settings, "dify_profile_api_key", "test-key-not-real")
    monkeypatch.setattr(settings, "dify_profile_version", "profile-2026-10")
    monkeypatch.setattr(settings, "dify_profile_published", True)
    monkeypatch.setattr(settings, "dify_profile_evaluated", True)


def _unconfigure_profile(monkeypatch):
    """显式置空 profile workflow，保证“未配置”用例不依赖外部 shell。"""
    monkeypatch.setattr(settings, "dify_profile_api_key", "")
    monkeypatch.setattr(settings, "dify_profile_version", "")
    monkeypatch.setattr(settings, "dify_profile_published", False)
    monkeypatch.setattr(settings, "dify_profile_evaluated", False)


class _FixedClient:
    """返回固定输出的 client 替身，用来覆盖非法 Schema/伪造 requirement 分支。"""

    last_meta = {"model": "fake", "tokens": 0, "engine_run_id": "fake"}

    def __init__(self, result):
        self.result = result

    def run(self, workflow, inputs):
        return self.result


def _match_with_gaps() -> dict:
    """建一份有 missing_evidence/unknown 缺口的匹配报告。"""
    _resume_id, resume_version = _confirmed_resume(
        "Dify 资料补全简历",
        [{"item_type": "skill", "data": {"skills": ["Python"]}, "position": 0}],
    )
    job_version = _confirmed_job("Dify 资料补全岗位", [
        {"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0},
        {"category": "skill", "text": "Kubernetes", "weight": 2, "required": True, "position": 1},
        {"category": "experience", "text": "跨团队协作经验", "weight": 1, "required": False, "position": 2},
    ])
    return _match(resume_version["id"], job_version["id"])


def _generate_via_service(match_id: str, client) -> dict:
    with SessionLocal() as session:
        return profile_completion.generate_profile_questions(session, "local-owner", match_id, client=client)


def test_profile_questions_use_mock_dify_when_configured(monkeypatch):
    """场景：profile 配置齐全 + Mock；预期用 AI 问题，requirement_id 全来自报告缺口。"""
    _configure_profile(monkeypatch)
    match = _match_with_gaps()

    body = _generate_via_service(match["id"], MockDifyClient())

    assert body["match_id"] == match["id"]
    assert body["warnings"] == []
    gaps = [item for item in match["items"] if item["status"] in {"missing_evidence", "unknown"}]
    assert [question["requirement_id"] for question in body["questions"]] == [item["requirement_id"] for item in gaps]
    assert all(question["question"].startswith("Mock 问题") for question in body["questions"])


def test_profile_questions_reject_fabricated_requirement_and_fall_back(monkeypatch):
    """场景：AI 返回不存在的 requirement_id；预期拒绝并回退模板。"""
    _configure_profile(monkeypatch)
    match = _match_with_gaps()
    fake = _FixedClient({
        "questions": [{
            "requirement_id": "not-a-real-requirement",
            "requirement_text": "伪造要求",
            "question": "伪造问题",
            "status": "missing_evidence",
        }]
    })

    body = _generate_via_service(match["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    gaps = {item["requirement_id"] for item in match["items"] if item["status"] in {"missing_evidence", "unknown"}}
    assert all(question["requirement_id"] in gaps for question in body["questions"])
    assert all(question["question"].startswith("请补充你在") for question in body["questions"])


def test_profile_questions_reject_unknown_ai_field_and_fall_back(monkeypatch):
    """场景：AI 输出多出未知字段；预期严格 Schema 拒绝并回退模板。"""
    _configure_profile(monkeypatch)
    match = _match_with_gaps()
    gap = next(item for item in match["items"] if item["status"] in {"missing_evidence", "unknown"})
    fake = _FixedClient({
        "questions": [{
            "requirement_id": gap["requirement_id"],
            "requirement_text": gap["requirement_text"],
            "question": "带额外字段的问题。",
            "status": gap["status"],
            "answer": "不该出现",
        }]
    })

    body = _generate_via_service(match["id"], fake)

    assert body["warnings"] == ["ai_fallback"]
    assert all(question["question"] != "带额外字段的问题。" for question in body["questions"])


def test_profile_questions_unconfigured_keeps_deterministic_fallback(monkeypatch):
    """场景：profile 未配置；预期完全不调 Dify，模板问题与报告缺口一致。"""
    _unconfigure_profile(monkeypatch)
    match = _match_with_gaps()

    body = _generate_via_service(match["id"], MockDifyClient())

    assert body["warnings"] == ["ai_fallback"]
    gaps = [item for item in match["items"] if item["status"] in {"missing_evidence", "unknown"}]
    assert [question["requirement_id"] for question in body["questions"]] == [item["requirement_id"] for item in gaps]
    assert all(not question["question"].startswith("Mock 问题") for question in body["questions"])
