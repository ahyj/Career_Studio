"""V1.5 FUT-10：投递漏斗/渠道/阶段耗时只读聚合。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _application(channel: str = "内推"):
    resume = client.post("/api/resumes", json={"title": "统计简历"}).json()
    version = resume["versions"][0]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "summary", "data": {"text": "五年经验"}},
    ]})
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    job = client.post("/api/jobs", json={"title": "统计岗位", "jd_text": "Python"}).json()
    jv = job["versions"][0]
    client.put(f"/api/job-versions/{jv['id']}/requirements", json={"requirements": [
        {"category": "skill", "text": "Python", "weight": 2, "required": True, "position": 0},
    ]})
    client.post(f"/api/job-versions/{jv['id']}/confirm")
    created = client.post("/api/applications", json={
        "job_version_id": jv["id"], "resume_version_id": version["id"], "channel": channel,
    }).json()
    return created["id"]


def test_application_stats_funnel_channel_and_small_sample():
    first = _application("内推")
    second = _application("官网")
    assert client.post(f"/api/applications/{first}/status", json={"status": "applied"}).status_code == 200
    assert client.post(f"/api/applications/{second}/status", json={"status": "screening"}).status_code == 200
    body = client.get("/api/applications/stats").json()
    assert body["sample_size"] >= 2 and body["small_sample"] == (body["sample_size"] < 5)
    assert body["current_counts"]["screening"] >= 1
    # 到达计数来自事件，不因当前状态回退而丢失。
    assert body["reached_counts"]["applied"] >= 1 and body["reached_counts"]["screening"] >= 1
    channels = {item["channel"]: item for item in body["channels"]}
    assert channels["内推"]["total"] >= 1 and channels["官网"]["total"] >= 1
    assert "notes" not in str(body)


def test_application_stats_empty_is_safe():
    # 每个测试共享临时库；不假设完全没有数据，只验证结构稳定且不泄露正文。
    body = client.get("/api/applications/stats").json()
    assert isinstance(body["sample_size"], int)
    assert isinstance(body["channels"], list) and isinstance(body["stage_durations"], list)
    assert "note" in body
