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
