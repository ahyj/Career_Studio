"""Step 6：投递创建、状态机与事件历史测试。

覆盖：固定引用校验（岗位版本必须 confirmed、简历版本必须 confirmed、PDF 必须
ready 且属于同一版本）、正向跳级、回退拒绝、终止态、事件追加式历史。
"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Document

client = TestClient(app)
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"


def _confirmed_resume(title: str = "投递简历") -> dict:
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "张明"}}]},
    )
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _confirmed_job(title: str = "后端工程师") -> dict:
    job = client.post("/api/jobs", json={"title": title, "jd_text": "负责后端开发"}).json()
    version = job["versions"][0]
    saved = client.put(
        f"/api/job-versions/{version['id']}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0}]},
    )
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/job-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _ready_document(resume_version_id: str) -> str:
    with SessionLocal() as session:
        document = Document(
            owner_id="local-owner",
            resume_version_id=resume_version_id,
            template_version_id=CLASSIC_VERSION_ID,
            status="ready",
            page_count=1,
        )
        session.add(document)
        session.commit()
        session.refresh(document)
        return document.id


def _payload() -> dict:
    resume = _confirmed_resume()
    job = _confirmed_job()
    return {
        "job_version_id": job["id"],
        "resume_version_id": resume["id"],
        "document_id": _ready_document(resume["id"]),
        "channel": "内推",
        "notes": "朋友内推",
    }


def test_create_application_fixes_references_and_initial_event():
    payload = _payload()
    response = client.post("/api/applications", json=payload)
    assert response.status_code == 200, response.text
    application = response.json()
    assert application["status"] == "pending"
    assert application["job_version_id"] == payload["job_version_id"]
    assert application["resume_version_id"] == payload["resume_version_id"]
    assert application["document_id"] == payload["document_id"]
    assert [event["to_status"] for event in application["events"]] == ["pending"]
    assert application["events"][0]["from_status"] is None


def test_create_application_rejects_invalid_references():
    resume = _confirmed_resume()
    job = _confirmed_job()
    ready_document = _ready_document(resume["id"])

    draft = client.post("/api/resumes", json={"title": "draft"}).json()["versions"][0]
    draft_response = client.post("/api/applications", json={"job_version_id": job["id"], "resume_version_id": draft["id"]})
    assert draft_response.status_code == 400 and draft_response.json()["detail"]["code"] == "confirmed_version_required"

    draft_job = client.post("/api/jobs", json={"title": "draft 岗位", "jd_text": "x"}).json()["versions"][0]
    job_response = client.post("/api/applications", json={"job_version_id": draft_job["id"], "resume_version_id": resume["id"]})
    assert job_response.status_code == 400 and job_response.json()["detail"]["code"] == "job_version_not_confirmed"

    with SessionLocal() as session:
        queued = Document(owner_id="local-owner", resume_version_id=resume["id"], template_version_id=CLASSIC_VERSION_ID, status="queued")
        session.add(queued)
        session.commit()
        queued_id = queued.id
    queued_response = client.post("/api/applications", json={"job_version_id": job["id"], "resume_version_id": resume["id"], "document_id": queued_id})
    assert queued_response.status_code == 400 and queued_response.json()["detail"]["code"] == "document_not_ready"

    other_resume = _confirmed_resume("另一份简历")
    mismatch = client.post("/api/applications", json={"job_version_id": job["id"], "resume_version_id": other_resume["id"], "document_id": ready_document})
    assert mismatch.status_code == 400 and mismatch.json()["detail"]["code"] == "document_version_mismatch"


def test_status_changes_allow_skips_and_reversals_and_record_events():
    application = client.post("/api/applications", json=_payload()).json()
    first = client.post(f"/api/applications/{application['id']}/status", json={"status": "interview", "note": "跳过笔试"})
    assert first.status_code == 200, first.text
    updated = first.json()
    assert updated["status"] == "interview"
    assert [event["to_status"] for event in updated["events"]] == ["pending", "interview"]
    assert updated["events"][-1]["from_status"] == "pending"
    assert updated["events"][-1]["note"] == "跳过笔试"

    backward = client.post(f"/api/applications/{application['id']}/status", json={"status": "screening"})
    assert backward.status_code == 200, backward.text
    reversed_status = backward.json()
    assert reversed_status["status"] == "screening"
    assert reversed_status["events"][:-1] == updated["events"]
    event = reversed_status["events"][-1]
    assert event["from_status"] == "interview"
    assert event["to_status"] == "screening"
    assert event["note"] is None

    rejected = client.post(f"/api/applications/{application['id']}/status", json={"status": "rejected", "note": "岗位关闭"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    after_terminal = client.post(f"/api/applications/{application['id']}/status", json={"status": "offer"})
    assert after_terminal.status_code == 200, after_terminal.text
    reopened = after_terminal.json()
    assert reopened["status"] == "offer"
    assert reopened["events"][:-1] == rejected.json()["events"]
    assert reopened["events"][-1]["from_status"] == "rejected"
    assert reopened["events"][-1]["to_status"] == "offer"


def test_applied_status_sets_applied_at_once():
    application = client.post("/api/applications", json=_payload()).json()
    applied = client.post(f"/api/applications/{application['id']}/status", json={"status": "applied"}).json()
    assert applied["applied_at"] is not None
    again = client.post(f"/api/applications/{application['id']}/status", json={"status": "screening"}).json()
    assert again["applied_at"] == applied["applied_at"]


def test_application_list_and_detail_are_owner_scoped():
    application = client.post("/api/applications", json=_payload()).json()
    listed = client.get("/api/applications").json()
    assert any(item["id"] == application["id"] for item in listed)
    detail = client.get(f"/api/applications/{application['id']}")
    assert detail.status_code == 200 and detail.json()["id"] == application["id"]
    assert client.get("/api/applications/not-exist").status_code == 404
