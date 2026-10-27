"""FUT-03 岗位版本历史：版本列表、复制新草稿、版本 diff 与越权隔离。

沿用 conftest 的临时 SQLite 与 AUTH_DISABLED=true（owner=local-owner）；
越权场景直接在临时库写入另一个 owner 的数据，不调用真实 Dify/网络。
"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Job, JobRequirement, JobVersion

client = TestClient(app)


def _confirmed_job(requirements, title="后端工程师", jd_text="JD v1"):
    """创建岗位、写入要求并确认，返回岗位、首版和带 id 的要求。"""
    job = client.post("/api/jobs", json={"title": title, "jd_text": jd_text}).json()
    version = job["versions"][0]
    written = client.put(f"/api/job-versions/{version['id']}/requirements", json={"requirements": requirements})
    assert written.status_code == 200, written.text
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return job, version, written.json()["requirements"]


def test_list_versions_returns_summary_sorted_by_number():
    """场景：确认首版后查看版本历史；预期按版本号升序返回摘要与要求数量。"""
    job, version, _ = _confirmed_job([
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
        {"category": "education", "text": "本科", "weight": 1, "position": 1},
    ])

    response = client.get(f"/api/jobs/{job['id']}/versions")
    assert response.status_code == 200, response.text
    versions = response.json()
    assert [item["number"] for item in versions] == [1]
    assert versions[0]["id"] == version["id"]
    assert versions[0]["status"] == "confirmed"
    assert versions[0]["requirements_count"] == 2
    assert versions[0]["confirmed_at"]


def test_create_version_copies_requirements_and_rejects_second_draft():
    """场景：从已确认首版新建草稿；预期版本号+1、复制要求且 id 全新；再建返回 draft_exists。"""
    job, version, requirements = _confirmed_job([
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
        {"category": "education", "text": "本科", "weight": 1, "position": 1},
    ])

    created = client.post(f"/api/jobs/{job['id']}/versions", json={"from_version_id": version["id"]})
    assert created.status_code == 200, created.text
    new = created.json()
    assert new["number"] == 2 and new["status"] == "draft"
    assert new["title"] == "后端工程师" and new["jd_text"] == "JD v1"
    assert [(item["category"], item["text"], item["weight"], item["required"], item["position"]) for item in new["requirements"]] == [
        ("skill", "Python", 2, True, 0),
        ("education", "本科", 1, False, 1),
    ]
    # 复制要求必须是新 id，旧版本保持不可变。
    assert {item["id"] for item in new["requirements"]}.isdisjoint({item["id"] for item in requirements})

    again = client.post(f"/api/jobs/{job['id']}/versions", json={"from_version_id": version["id"]})
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "job_version_draft_exists"


def test_diff_versions_reports_added_removed_changed():
    """场景：新草稿改一条、删一条、加一条；预期 diff 分别落到 changed/removed/added。"""
    job, v1, _ = _confirmed_job([
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
        {"category": "skill", "text": "SQL", "weight": 1, "position": 1},
        {"category": "education", "text": "本科", "weight": 1, "position": 2},
    ])
    v2 = client.post(f"/api/jobs/{job['id']}/versions", json={"from_version_id": v1["id"]}).json()
    updated = client.put(f"/api/job-versions/{v2['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
        {"category": "education", "text": "本科", "weight": 1, "position": 1},
        {"category": "skill", "text": "Docker", "weight": 1, "position": 2},
    ]})
    assert updated.status_code == 200, updated.text

    response = client.get(f"/api/job-versions/{v1['id']}/diff/{v2['id']}")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["title"] == {"before": "后端工程师", "after": "后端工程师"}
    assert [item["text"] for item in payload["requirements"]["added"]] == ["Docker"]
    assert [item["text"] for item in payload["requirements"]["removed"]] == ["SQL"]
    changed = payload["requirements"]["changed"]
    assert [item["after"]["text"] for item in changed] == ["Python"]
    assert changed[0]["before"]["weight"] == 2 and changed[0]["after"]["weight"] == 3

    # 同一版本对比：无变化数组为空，前端无需判空。
    same = client.get(f"/api/job-versions/{v1['id']}/diff/{v1['id']}").json()
    assert same["requirements"] == {"added": [], "removed": [], "changed": []}


def test_versions_and_diff_are_owner_scoped():
    """场景：另一个 owner 的岗位/版本；预期列表、新建、diff 全部 404，不泄露数据。"""
    with SessionLocal() as session:
        job = Job(owner_id="other-owner", title="别人的岗位")
        version = JobVersion(job_id=job.id, owner_id="other-owner", number=1, status="draft", title="别人的岗位", jd_text="secret")
        version.requirements = [JobRequirement(owner_id="other-owner", category="skill", text="Go", weight=1, required=True, position=0)]
        job.versions = [version]
        session.add(job)
        session.commit()
        job_id, version_id = job.id, version.id

    assert client.get(f"/api/jobs/{job_id}/versions").status_code == 404
    assert client.post(f"/api/jobs/{job_id}/versions", json={"from_version_id": version_id}).status_code == 404
    assert client.get(f"/api/job-versions/{version_id}/diff/{version_id}").status_code == 404

    # 请求体严格校验：未知字段必须 422，不能被静默忽略。
    own_job, own_version, _ = _confirmed_job([{"category": "skill", "text": "Python", "weight": 1, "position": 0}])
    assert client.post(f"/api/jobs/{own_job['id']}/versions", json={"from_version_id": own_version["id"], "extra": 1}).status_code == 422
