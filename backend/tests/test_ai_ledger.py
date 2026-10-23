"""AI03 账本字段：模型/token/Dify 运行 ID/输入哈希/决定时间。"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.integrations.dify import MockDifyClient
from app.main import app
from app.services.ai import run_ai

client = TestClient(app)


def test_ai_run_ledger_and_decided_at_are_persisted():
    resume = client.post("/api/resumes", json={"title": "Ledger"}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "project", "data": {"text": "事实"}}]},
    ).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation = client.post(
        f"/api/ai/preparations?version_id={version['id']}",
        json={"item_ids": [saved["items"][0]["id"]], "confirmed": True},
    ).json()
    run = client.post("/api/ai/runs", json={"preparation_id": preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session, "local-owner", run["id"], client=MockDifyClient())

    detail = client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"] == "succeeded"
    assert detail["model"] == "mock"
    assert detail["tokens"] == 0
    assert detail["engine_run_id"].startswith("mock-")
    assert detail["input_hash"]
    assert "prompt_set_version" in detail
    assert detail["suggestions"][0]["decided_at"] is None

    suggestion_id = detail["suggestions"][0]["id"]
    decision = client.post(f"/api/ai/suggestions/{suggestion_id}/decision", json={"decision": "accepted"})
    assert decision.status_code == 200, decision.text
    after = client.get(f"/api/ai/runs/{run['id']}").json()
    assert after["suggestions"][0]["decided_at"] is not None
