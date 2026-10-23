from fastapi.testclient import TestClient
from app.main import app
from app.db.session import SessionLocal
from app.models import Task
from app.tasks.worker import claim
client=TestClient(app)
def test_health(): assert client.get("/health").json()=={"status":"ok"}
def test_resume_confirm_restore():
    r=client.post("/api/resumes",json={"title":"Main"}).json(); v=r["versions"][0]
    assert client.put(f"/api/resume-versions/{v['id']}/items",json=[{"item_type":"basics","data":{"name":"A"}}]).status_code==200
    assert client.post(f"/api/resume-versions/{v['id']}/confirm").json()["status"]=="confirmed"
    assert client.put(f"/api/resume-versions/{v['id']}/items",json=[]).status_code==400
    restored=client.post(f"/api/resume-versions/{v['id']}/restore").json(); assert restored["status"]=="draft" and restored["number"]==2
def test_markdown_upload_and_extract():
    r=client.post("/api/files",headers={"x-filename":"notes.md","content-type":"text/markdown"},content=b"# Facts")
    assert r.status_code==200
    text=client.get(f"/api/files/{r.json()['id']}/text")
    assert text.json()["status"]=="succeeded" and "Facts" in text.json()["text"]
def test_preview_and_confirmed_preview():
    r=client.post("/api/resumes",json={"title":"Preview"}).json(); v=r["versions"][0]
    client.put(f"/api/resume-versions/{v['id']}/items",json=[{"item_type":"basics","data":{"name":"A"}}])
    assert client.get(f"/api/resume-versions/{v['id']}/preview").status_code==200
    assert client.post(f"/api/resume-versions/{v['id']}/confirm").status_code==200
def test_task_claim_sets_lease_and_cancel():
    with SessionLocal() as session:
        task=Task(owner_id="local-owner",kind="test"); session.add(task); session.commit()
        claimed=claim(session); assert claimed.status=="running" and claimed.lease_until is not None
        response=client.post(f"/api/tasks/{claimed.id}/cancel"); assert response.status_code==200 and response.json()["cancel_requested"] is True

def test_matching_is_deterministic_and_keeps_unknown_out_of_score():
    resume = client.post("/api/resumes", json={"title":"Match"}).json(); rv = resume["versions"][0]
    client.put(f"/api/resume-versions/{rv['id']}/items", json=[{"item_type":"projects","data":{"tech":"JavaScript"}}])
    client.post(f"/api/resume-versions/{rv['id']}/confirm")
    job = client.post("/api/jobs", json={"title":"Engineer","jd_text":"JD"}).json(); jv = job["versions"][0]
    requirements = [{"category":"skill","text":"JS","weight":2,"required":True,"position":0},{"category":"education","text":"本科","weight":1,"required":False,"position":1}]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements":requirements})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    first = client.post("/api/matches", json={"resume_version_id":rv["id"],"job_version_id":jv["id"]}).json()
    second = client.post("/api/matches", json={"resume_version_id":rv["id"],"job_version_id":jv["id"]}).json()
    assert first["overall_score"] == second["overall_score"]
    assert first["summary"]["unknown_count"] == 1
    assert first["items"][0]["status"] == "matched" and first["items"][0]["evidence"]
    assert first["items"][1]["status"] == "unknown" and first["items"][1]["score"] is None

def test_job_to_match_report_exposes_locatable_evidence_and_history():
    resume = client.post("/api/resumes", json={"title": "Backend"}).json()
    resume_version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{resume_version['id']}/items", json=[
        {"item_type": "project", "data": {"text": "使用 Python 构建任务系统"}, "position": 0}
    ]).json()
    item_id = saved["items"][0]["id"]
    client.post(f"/api/resume-versions/{resume_version['id']}/confirm")

    job = client.post("/api/jobs", json={"title": "后端工程师", "jd_text": "熟悉 Python"}).json()
    job_version = job["versions"][0]
    client.put(f"/api/job-versions/{job_version['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "source_quote": "熟悉 Python", "position": 0}
    ]})
    client.post(f"/api/job-versions/{job_version['id']}/confirm")

    resumes = client.get("/api/resumes")
    jobs = client.get("/api/jobs")
    assert resumes.status_code == jobs.status_code == 200
    assert any(row["id"] == resume["id"] for row in resumes.json())
    assert any(row["id"] == job["id"] for row in jobs.json())

    created = client.post("/api/matches", json={
        "resume_version_id": resume_version["id"], "job_version_id": job_version["id"]
    })
    assert created.status_code == 200
    report = created.json()
    item = report["items"][0]
    assert item["requirement_text"] == "Python"
    assert item["evidence"][0]["item_id"] == item_id

    history = client.get("/api/matches", params={"job_version_id": job_version["id"]})
    assert history.status_code == 200
    assert any(row["id"] == report["id"] for row in history.json())
