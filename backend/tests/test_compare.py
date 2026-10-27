"""FUT-04 多岗位匹配对比、简历版本 diff 与匹配报告 Markdown 导出。

沿用 conftest 的临时 SQLite 与 AUTH_DISABLED=true（owner=local-owner）；
越权场景直接在临时库写入另一个 owner 的岗位/简历/匹配，不调用真实 Dify。
"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Job, JobRequirement, JobVersion, Resume, ResumeVersion
from app.services.matching import create_match

client = TestClient(app)


def _confirmed_resume(items):
    """创建简历、保存条目并确认，返回简历、版本和带 id 的条目。"""
    resume = client.post("/api/resumes", json={"title": "主简历"}).json()
    version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return resume, version, saved.json()["items"]


def _confirmed_job(title, requirements):
    """创建岗位、写入要求并确认，返回首版。"""
    job = client.post("/api/jobs", json={"title": title, "jd_text": "JD"}).json()
    version = job["versions"][0]
    written = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert written.status_code == 200, written.text
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return version


def _match(resume_version, job_version):
    """调用匹配 API 并断言成功。"""
    response = client.post("/api/matches", json={"resume_version_id": resume_version["id"], "job_version_id": job_version["id"]})
    assert response.status_code == 200, response.text
    return response.json()


def test_compare_two_and_three_matches_keeps_reports_unchanged():
    """场景：同一简历对 3 个岗位各生成报告；预期 2/3 个都能对比且原报告不变。"""
    _, resume_version, _ = _confirmed_resume([{"item_type": "project", "data": {"text": "熟练 Python 与 SQL"}, "position": 0}])
    job_a = _confirmed_job("岗位A", [{"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0}])
    job_b = _confirmed_job("岗位B", [{"category": "skill", "text": "Go", "weight": 1, "required": True, "position": 0}])
    job_c = _confirmed_job("岗位C", [{"category": "education", "text": "硕士", "weight": 1, "position": 0}])
    m1, m2, m3 = (_match(resume_version, job) for job in (job_a, job_b, job_c))

    response = client.get(f"/api/matches/compare?ids={m1['id']},{m2['id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert [match["id"] for match in body["matches"]] == [m1["id"], m2["id"]]
    assert [metric["match_id"] for metric in body["metrics"]] == [m1["id"], m2["id"]]
    assert body["note"] == "只读对比，不改变原匹配结果"
    assert set(body["metrics"][0]) == {
        "match_id",
        "overall_score",
        "weighted_coverage",
        "evidence_coverage",
        "required_coverage",
        "hard_status",
        "unknown_count",
    }

    three = client.get(f"/api/matches/compare?ids={m1['id']},{m2['id']},{m3['id']}")
    assert three.status_code == 200, three.text
    assert len(three.json()["matches"]) == 3
    # 对比是只读的：原报告接口返回内容必须与创建时完全一致。
    assert client.get(f"/api/matches/{m1['id']}").json() == m1


def test_compare_rejects_invalid_selection():
    """场景：不足 2 个、重复、超过 3 个；预期统一 400 compare_invalid_selection。"""
    _, resume_version, _ = _confirmed_resume([{"item_type": "project", "data": {"text": "Python"}, "position": 0}])
    job = _confirmed_job("选岗", [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}])
    match = _match(resume_version, job)

    for ids in ("", match["id"], f"{match['id']},{match['id']}", "a,b,c,d"):
        response = client.get("/api/matches/compare", params={"ids": ids})
        assert response.status_code == 400, (ids, response.text)
        assert response.json()["detail"]["code"] == "compare_invalid_selection"


def test_resume_version_diff_reports_entry_changes():
    """场景：恢复旧版后改两条、删一条、加一条；预期 changed/removed/added 且按 position 排序。"""
    _, version, _ = _confirmed_resume([
        {"item_type": "basics", "data": {"name": "张三"}, "position": 0},
        {"item_type": "project", "data": {"text": "旧项目"}, "position": 1},
        {"item_type": "skill", "data": {"text": "Python"}, "position": 2},
    ])
    draft = client.post(f"/api/resume-versions/{version['id']}/restore").json()
    updated = client.put(f"/api/resume-versions/{draft['id']}/items", json={"revision": draft["revision"], "items": [
        {"item_type": "basics", "data": {"name": "李四"}, "position": 0},
        {"item_type": "project", "data": {"text": "新项目"}, "position": 1},
        {"item_type": "skill", "data": {"text": "Docker"}, "position": 3},
    ]})
    assert updated.status_code == 200, updated.text

    response = client.get(f"/api/resume-versions/{version['id']}/diff/{draft['id']}")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [entry["after"]["data"] for entry in payload["changed"]] == [{"name": "李四"}, {"text": "新项目"}]
    assert [entry["data"]["text"] for entry in payload["removed"]] == ["Python"]
    assert [entry["data"]["text"] for entry in payload["added"]] == ["Docker"]
    assert [entry["after"]["position"] for entry in payload["changed"]] == [0, 1]


def test_export_markdown_contains_score_and_versions():
    """场景：导出已生成报告；预期 Markdown 附件含岗位/简历版本、分数与逐条结果。"""
    _, resume_version, _ = _confirmed_resume([{"item_type": "project", "data": {"text": "熟练 Python"}, "position": 0}])
    job = _confirmed_job("导出岗位", [{"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0}])
    match = _match(resume_version, job)

    response = client.get(f"/api/matches/{match['id']}/export.md")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="match-report.md"' in response.headers["content-disposition"]
    text = response.text
    assert "# 匹配报告：导出岗位" in text
    assert "- 岗位版本：v1（导出岗位）" in text
    assert "- 简历版本：v1（主简历）" in text
    assert f"- 总分：{match['overall_score'] * 100:.1f}%" in text
    assert "### Python" in text
    assert "matched" in text
    assert "熟练 Python" in text


def test_compare_export_and_resume_diff_are_owner_scoped():
    """场景：另一个 owner 的匹配/简历版本/岗位版本；预期对比、导出、diff 全部 404。"""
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
        foreign_resume_version_id = resume_version.id
        foreign_job_version_id = job_version.id

    assert client.get(f"/api/matches/{foreign_match_id}").status_code == 404
    assert client.get(f"/api/matches/{foreign_match_id}/export.md").status_code == 404
    assert client.get(f"/api/resume-versions/{foreign_resume_version_id}/diff/{foreign_resume_version_id}").status_code == 404
    assert client.get(f"/api/job-versions/{foreign_job_version_id}/diff/{foreign_job_version_id}").status_code == 404

    _, local_resume, _ = _confirmed_resume([{"item_type": "project", "data": {"text": "Python"}, "position": 0}])
    local_job = _confirmed_job("本地岗位", [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}])
    local_match = _match(local_resume, local_job)
    assert client.get(f"/api/matches/compare?ids={local_match['id']},{foreign_match_id}").status_code == 404
