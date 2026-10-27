"""AI 对比摘要：Mock 服务/路由契约测试（不调用真实 Dify）。"""
import json

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.integrations.dify import DifyError, MockDifyClient
from app.main import app
from app.models import AIPreparation, AIRun, AIRunStep
from app.services import compare_summary as summary_service

client = TestClient(app)


def _confirmed_pair():
    resume = client.post("/api/resumes", json={"title": "AI 摘要简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年后端经验"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "AI 摘要岗位", "jd_text": "Python"}).json()
    jv = job["versions"][0]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0},
    ]})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    first = client.post("/api/matches", json={"resume_version_id": version["id"], "job_version_id": jv["id"]}).json()
    second = client.post("/api/matches", json={"resume_version_id": version["id"], "job_version_id": jv["id"]}).json()
    return first["id"], second["id"]


def test_compare_summary_with_mock(monkeypatch):
    first, second = _confirmed_pair()
    monkeypatch.setattr(summary_service, "configured_client", lambda: MockDifyClient())
    response = client.post("/api/matches/compare-summary", json={"ids": [first, second]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"] and body["priorities"]
    assert body["workflow_version"]
    assert all(item["match_id"] in {first, second} for item in body["priorities"])


def test_compare_summary_writes_success_ledger(monkeypatch):
    """场景：Mock 摘要成功；预期一条 run/step，账本只存哈希与计数，不存正文。"""
    first, second = _confirmed_pair()
    monkeypatch.setattr(summary_service, "configured_client", lambda: MockDifyClient())
    body = client.post("/api/matches/compare-summary", json={"ids": [first, second]}).json()
    assert body["run_id"]

    with SessionLocal() as session:
        run = session.get(AIRun, body["run_id"])
        assert run is not None
        assert run.status == "succeeded"
        assert run.workflow_version == body["workflow_version"]
        assert run.input_hash and run.output_hash
        assert run.model == "mock" and run.tokens == 0
        assert run.duration_ms is not None and run.finished_at is not None
        preparation = session.get(AIPreparation, run.preparation_id)
        assert preparation.task_type == "compare_summary"
        assert preparation.scope == {"match_ids": [first, second]}
        steps = session.query(AIRunStep).filter_by(run_id=run.id).all()
        assert len(steps) == 1
        assert steps[0].step == "compare_v1" and steps[0].status == "succeeded"
        assert steps[0].input_hash == run.input_hash and steps[0].output_hash == run.output_hash
        # 账本不复制岗位/简历正文。
        dumped = json.dumps(preparation.scope, ensure_ascii=False)
        assert "五年后端经验" not in dumped and "AI 摘要岗位" not in dumped


def test_compare_summary_writes_failed_ledger(monkeypatch):
    """场景：Dify 调用失败；预期 API 报错但落一条 failed run/step 并写 error_code。"""
    first, second = _confirmed_pair()

    class _FailingClient:
        last_meta = {}

        def run(self, workflow, inputs):
            raise DifyError("ai_provider_error")

    monkeypatch.setattr(summary_service, "configured_client", lambda: _FailingClient())
    response = client.post("/api/matches/compare-summary", json={"ids": [first, second]})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "ai_provider_error"

    with SessionLocal() as session:
        preparation = (
            session.query(AIPreparation)
            .filter_by(task_type="compare_summary")
            .order_by(AIPreparation.created_at.desc())
            .first()
        )
        assert preparation is not None and preparation.scope == {"match_ids": [first, second]}
        run = session.query(AIRun).filter_by(preparation_id=preparation.id).one()
        assert run.status == "failed" and run.error_code == "ai_provider_error"
        assert run.output_hash is None and run.finished_at is not None
        step = session.query(AIRunStep).filter_by(run_id=run.id).one()
        assert step.status == "failed" and step.error_code == "ai_provider_error"
