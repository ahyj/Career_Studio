"""回收站严格拦截：父简历/岗位软删除后，所有版本级接口一律 404（FUT-06 补强）。

为什么单列：UI 会隐藏已删除对象，但版本级接口可以被直接 URL 调用；
必须保证“删除即不可读、不可写、不可派生”，恢复后立即恢复可用，
并且未删除版本的原行为（含 confirmed 不可变 400）不变。
"""
from fastapi.testclient import TestClient

from app.integrations.dify import MockDifyClient
from app.main import app

client = TestClient(app)
CLASSIC_TEMPLATE_VERSION_ID = "00000000-0000-4000-8000-000000000032"


def _resume_with_items(title: str = "严格拦截简历") -> tuple[str, str, int]:
    """建一份带条目的 draft 简历，返回 (简历 id, 版本 id, revision)。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "张三"}, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    return resume["id"], version["id"], saved.json()["revision"]


def _confirmed_resume(title: str = "严格拦截已确认简历") -> tuple[str, str]:
    resume_id, version_id, _ = _resume_with_items(title)
    assert client.post(f"/api/resume-versions/{version_id}/confirm").status_code == 200
    return resume_id, version_id


def _confirmed_job(title: str = "严格拦截岗位") -> tuple[str, str]:
    job = client.post("/api/jobs", json={"title": title, "jd_text": "Python"}).json()
    version = job["versions"][0]
    saved = client.put(
        f"/api/job-versions/{version['id']}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/job-versions/{version['id']}/confirm").status_code == 200
    return job["id"], version["id"]


def test_deleted_resume_blocks_all_version_endpoints():
    """场景：简历软删后直接访问其版本；预览/条目/确认/恢复/文档/PDF/diff/AI/匹配全部 404。"""
    resume_id, version_id, _ = _resume_with_items()
    _, other_version_id, _ = _resume_with_items("严格拦截对照简历")
    job = client.post("/api/jobs", json={"title": "删除简历后的匹配岗位", "jd_text": "Python"}).json()
    job_version_id = job["versions"][0]["id"]
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 200

    assert client.get(f"/api/resumes/{resume_id}").status_code == 404
    assert client.get(f"/api/resume-versions/{version_id}/preview").status_code == 404
    assert client.put(f"/api/resume-versions/{version_id}/items", json={"revision": 1, "items": []}).status_code == 404
    assert client.post(f"/api/resume-versions/{version_id}/confirm").status_code == 404
    assert client.post(f"/api/resume-versions/{version_id}/restore").status_code == 404
    assert client.get(f"/api/resume-versions/{version_id}/diff/{other_version_id}").status_code == 404
    # 任一侧删除都要 404：另一侧调用同样不能读到已删除版本。
    assert client.get(f"/api/resume-versions/{other_version_id}/diff/{version_id}").status_code == 404
    assert client.post(
        f"/api/resume-versions/{version_id}/documents",
        json={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 404
    assert client.get(
        f"/api/resume-versions/{version_id}/preview.pdf",
        params={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 404
    assert client.post(
        "/api/ai/preparations",
        params={"version_id": version_id},
        json={"item_ids": [], "confirmed": True},
    ).status_code == 404
    assert client.post(
        "/api/matches",
        json={"resume_version_id": version_id, "job_version_id": job_version_id},
    ).status_code == 404

    # 恢复后所有接口立即恢复可用。
    assert client.post(f"/api/recycle-bin/resume/{resume_id}/restore").status_code == 200
    assert client.get(f"/api/resumes/{resume_id}").status_code == 200
    assert client.get(f"/api/resume-versions/{version_id}/preview").status_code == 200
    revision = client.get(f"/api/resumes/{resume_id}").json()["versions"][0]["revision"]
    saved = client.put(
        f"/api/resume-versions/{version_id}/items",
        json={"revision": revision, "items": [{"item_type": "basics", "data": {"name": "李四"}, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version_id}/confirm").status_code == 200
    assert client.get(
        f"/api/resume-versions/{version_id}/preview.pdf",
        params={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 200
    assert client.post(
        f"/api/resume-versions/{version_id}/documents",
        json={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 200
    assert client.get(f"/api/resume-versions/{version_id}/diff/{other_version_id}").status_code == 200
    assert client.post(
        "/api/ai/preparations",
        params={"version_id": version_id},
        json={"item_ids": [], "confirmed": True},
    ).status_code == 200


def test_deleted_job_blocks_all_version_endpoints(monkeypatch):
    """场景：岗位软删后版本列表/新建/更新/要求/确认/对比/抽取/匹配全部 404；恢复后可用。"""
    import app.services.jd_extract as jd_extract_service

    monkeypatch.setattr(jd_extract_service, "configured_client", lambda: MockDifyClient())

    _, resume_version_id = _confirmed_resume()
    job_id, version_id = _confirmed_job()
    created = client.post(f"/api/jobs/{job_id}/versions", json={"from_version_id": version_id})
    assert created.status_code == 200, created.text
    draft_version_id = created.json()["id"]
    assert client.delete(f"/api/jobs/{job_id}").status_code == 200

    assert client.get(f"/api/jobs/{job_id}/versions").status_code == 404
    assert client.post(f"/api/jobs/{job_id}/versions", json={"from_version_id": version_id}).status_code == 404
    assert client.put(
        f"/api/job-versions/{draft_version_id}",
        json={"title": "改标题", "jd_text": "Python"},
    ).status_code == 404
    assert client.put(
        f"/api/job-versions/{draft_version_id}/requirements",
        json={"requirements": []},
    ).status_code == 404
    assert client.post(f"/api/job-versions/{draft_version_id}/confirm").status_code == 404
    assert client.get(f"/api/job-versions/{version_id}/diff/{draft_version_id}").status_code == 404
    assert client.get(f"/api/job-versions/{draft_version_id}/diff/{version_id}").status_code == 404
    assert client.post(f"/api/job-versions/{draft_version_id}/extract-requirements").status_code == 404
    assert client.post(
        "/api/matches",
        json={"resume_version_id": resume_version_id, "job_version_id": version_id},
    ).status_code == 404

    # 恢复后版本列表、更新、要求、对比、抽取与新建匹配都恢复可用。
    assert client.post(f"/api/recycle-bin/job/{job_id}/restore").status_code == 200
    assert client.get(f"/api/jobs/{job_id}/versions").status_code == 200
    assert client.put(
        f"/api/job-versions/{draft_version_id}",
        json={"title": "恢复后标题", "jd_text": "Python"},
    ).status_code == 200
    assert client.put(
        f"/api/job-versions/{draft_version_id}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}]},
    ).status_code == 200
    assert client.get(f"/api/job-versions/{version_id}/diff/{draft_version_id}").status_code == 200
    assert client.post(f"/api/job-versions/{draft_version_id}/extract-requirements").status_code == 200
    assert client.post(f"/api/job-versions/{draft_version_id}/confirm").status_code == 200
    assert client.post(
        "/api/matches",
        json={"resume_version_id": resume_version_id, "job_version_id": draft_version_id},
    ).status_code == 200


def test_active_versions_keep_previous_behavior():
    """场景：未删除版本；预期读取/预览/文档/对比正常，confirmed 不可变仍是 400 而非 404。"""
    resume_id, version_id = _confirmed_resume()
    assert client.get(f"/api/resumes/{resume_id}").status_code == 200
    assert client.get(f"/api/resume-versions/{version_id}/preview").status_code == 200
    assert client.get(
        f"/api/resume-versions/{version_id}/preview.pdf",
        params={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 200
    assert client.post(
        f"/api/resume-versions/{version_id}/documents",
        json={"template_version_id": CLASSIC_TEMPLATE_VERSION_ID},
    ).status_code == 200
    assert client.put(
        f"/api/resume-versions/{version_id}/items",
        json={"revision": 2, "items": []},
    ).status_code == 400
    assert client.post(f"/api/resume-versions/{version_id}/confirm").status_code == 400

    job_id, job_version_id = _confirmed_job()
    assert client.get(f"/api/jobs/{job_id}/versions").status_code == 200
    assert client.put(
        f"/api/job-versions/{job_version_id}",
        json={"title": "改标题", "jd_text": "Python"},
    ).status_code == 400
    assert client.put(
        f"/api/job-versions/{job_version_id}/requirements",
        json={"requirements": []},
    ).status_code == 400
    assert client.post(f"/api/job-versions/{job_version_id}/extract-requirements").status_code == 400
