"""真实 Dify smoke：只发匿名样例，不读业务库。"""
import json
import sys

from app.integrations.dify import DifyClient, DifyError

client = DifyClient(timeout=90)
resume = {"version_id": "smoke", "items": [
    {"id": "itm_smoke_1", "type": "summary", "data": {"text": "五年 Python 后端经验"}},
    {"id": "itm_smoke_2", "type": "skill", "data": {"name": "FastAPI"}},
]}
job = {"version_id": "jv_smoke", "title": "后端工程师", "requirements": [
    {"id": "req_smoke_1", "text": "Python", "category": "skill", "required": True, "weight": 2},
]}
cases = {
    "cover_v1": {"resume": resume, "job": job, "instruction": "只根据输入事实写 3 段中文求职信，不编造。"},
    "interview_v1": {"resume": resume, "job": job, "instruction": "生成 5 个中文面试问题与 STAR 提纲，缺失留空并标 need_fact。"},
    "profile_v1": {"match": {"items": [{"requirement_id": "req_smoke_1", "requirement_text": "Kubernetes", "status": "missing_evidence"}]}, "instruction": "只针对缺口提 1 个具体问题，不暗示答案。"},
}
for workflow, inputs in cases.items():
    try:
        result = client.run(workflow, inputs)
        print(f"{workflow}: OK keys={sorted(result) if isinstance(result, dict) else type(result).__name__}")
        print(json.dumps(result, ensure_ascii=False)[:300])
    except DifyError as exc:
        print(f"{workflow}: DifyError {exc.code}")
    except Exception as exc:  # noqa: BLE001 - smoke 只诊断
        print(f"{workflow}: {type(exc).__name__}: {str(exc)[:200]}")
