import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import AISuggestion, File, ResumeItem, ResumeVersion, Task
from app.schemas.common import ItemIn
from app.services.resumes import confirm as confirm_version, save_items
from app.tasks.worker import claim, run_once
from app.services.ai import _guard, cancel_run, decide, retry_run, run_ai
from app.integrations.dify import DifyError, MockDifyClient
from app.schemas.ai import SuggestionOut
client=TestClient(app)
def test_health(): assert client.get("/health").json()=={"status":"ok"}
def test_resume_confirm_restore():
    r=client.post("/api/resumes",json={"title":"Main"}).json(); v=r["versions"][0]
    saved=client.put(f"/api/resume-versions/{v['id']}/items",json={"revision":v["revision"],"items":[{"item_type":"basics","data":{"name":"A"}}]})
    assert saved.status_code==200 and saved.json()["revision"]==2
    assert client.post(f"/api/resume-versions/{v['id']}/confirm").json()["status"]=="confirmed"
    # confirmed 版本即使带当前 revision 也必须 400 不可变，不能返回 409。
    assert client.put(f"/api/resume-versions/{v['id']}/items",json={"revision":2,"items":[]}).status_code==400
    # 已确认版本优先按不可变处理：即使 revision 过期也返回 400，而不是 409。
    assert client.put(f"/api/resume-versions/{v['id']}/items",json={"revision":1,"items":[]}).status_code==400
    restored=client.post(f"/api/resume-versions/{v['id']}/restore").json(); assert restored["status"]=="draft" and restored["number"]==2

def test_resume_items_save_requires_matching_revision():
    """场景：旧 revision 提交（模拟另一标签页已保存）；预期 409，且库中条目保持最新快照。"""
    resume=client.post("/api/resumes",json={"title":"Conflict"}).json(); version=resume["versions"][0]
    ok=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"basics","data":{"name":"已保存姓名"},"position":0,"visible":True},
        {"item_type":"project","data":{"text":"不能被清空的项目"},"position":1,"visible":True},
    ]})
    assert ok.status_code==200 and ok.json()["revision"]==2
    conflict=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":1,"items":[{"item_type":"basics","data":{"name":"旧标签页姓名"}}]})
    assert conflict.status_code==409
    assert conflict.json()["detail"]["code"]=="revision_conflict"
    # 严格 Schema：请求体多余字段必须 422，不能被静默忽略后当成一次正常保存。
    assert client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":2,"items":[],"unknown":1}).status_code==422
    # revision 下界：0/负数属于入参错误，直接 422。
    assert client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":0,"items":[]}).status_code==422
    with SessionLocal() as session:
        stored=session.get(ResumeVersion,version["id"])
        items=session.query(ResumeItem).filter_by(version_id=version["id"]).order_by(ResumeItem.position).all()
        assert stored.revision==2
        assert [(item.item_type,item.data) for item in items]==[("basics",{"name":"已保存姓名"}),("project",{"text":"不能被清空的项目"})]

def test_resume_items_save_increments_revision_and_returns_items():
    """场景：连续两次基于最新 revision 保存；预期 revision 递增、条目完整，改姓名不丢其他条目。"""
    resume=client.post("/api/resumes",json={"title":"Revision"}).json(); version=resume["versions"][0]
    first=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"basics","data":{"name":"旧姓名"},"position":0,"visible":True},
        {"item_type":"project","data":{"text":"保留项目"},"position":1,"visible":True},
    ]})
    assert first.status_code==200 and first.json()["revision"]==2
    second=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":first.json()["revision"],"items":[
        {"item_type":"basics","data":{"name":"新姓名"},"position":0,"visible":True},
        {"item_type":"project","data":{"text":"保留项目"},"position":1,"visible":True},
    ]})
    assert second.status_code==200
    body=second.json()
    assert body["revision"]==3
    assert [item["item_type"] for item in body["items"]]==["basics","project"]
    assert body["items"][0]["data"]["name"]=="新姓名"
    assert body["items"][1]["data"]["text"]=="保留项目"
    detail=client.get(f"/api/resumes/{resume['id']}").json()
    stored=next(item for item in detail["versions"] if item["id"]==version["id"])
    assert stored["revision"]==3 and len(stored["items"])==2

def test_save_items_rejects_concurrent_confirm():
    """场景：读到 draft 后、保存前另一会话确认版本；预期条件 UPDATE 不命中，返回 confirmed_version_immutable。"""
    resume=client.post("/api/resumes",json={"title":"Race"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[{"item_type":"basics","data":{"name":"待确认"}}]})
    assert saved.status_code==200 and saved.json()["revision"]==2
    with SessionLocal() as stale:
        stale_version=stale.get(ResumeVersion, version["id"])
        with SessionLocal() as other:
            # 另一个会话完成确认，revision 不变，专门复现“状态竞态”。
            confirm_version(other, other.get(ResumeVersion, version["id"]))
        try:
            save_items(stale, "local-owner", stale_version, stale_version.revision, [ItemIn(item_type="basics", data={"name":"并发覆盖"})])
            assert False, "confirmed 版本不能被并发保存覆盖"
        except ValueError as exc:
            assert str(exc)=="confirmed_version_immutable"

def test_markdown_upload_and_extract():
    r=client.post("/api/files",headers={"x-filename":"notes.md","content-type":"text/markdown"},content=b"# Facts")
    assert r.status_code==200
    text=client.get(f"/api/files/{r.json()['id']}/text")
    assert text.json()["status"]=="succeeded" and "Facts" in text.json()["text"]
def test_preview_and_confirmed_preview():
    r=client.post("/api/resumes",json={"title":"Preview"}).json(); v=r["versions"][0]
    client.put(f"/api/resume-versions/{v['id']}/items",json={"revision":v["revision"],"items":[{"item_type":"basics","data":{"name":"A"}}]})
    assert client.get(f"/api/resume-versions/{v['id']}/preview").status_code==200
    assert client.post(f"/api/resume-versions/{v['id']}/confirm").status_code==200

def test_preview_escapes_user_content_before_and_after_confirm():
    """场景：姓名/标题/项目要点含脚本/标签注入；预期 draft 与 confirmed 预览都 200，且只输出转义文本。

    预览 URL 可被直接打开，不能假设外层有 iframe sandbox；预览已改为模板 HTML
    渲染（Jinja 自动转义），所以断言重点是“原始标签与可执行片段不出现、转义实体
    出现”，中文必须原样保留。载荷放在模板真正会渲染的字段里（姓名/求职意向/
    项目要点），否则转义逻辑没有被覆盖到。
    """
    resume=client.post("/api/resumes",json={"title":"转义预览"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"basics","data":{"name":"<script>alert(1)</script>","title":"求职<b>简历</b>","city":"中文正文保留","fields":{"city":{"show":True}}},"position":0,"visible":True},
        {"item_type":"project","data":{"name":"项目","bullets":["\"><img src=x onerror=alert(1)> 中文项目"]},"position":1,"visible":True},
    ]})
    assert saved.status_code==200
    # draft 允许预览是现有行为，止血不能顺手收紧它。
    draft=client.get(f"/api/resume-versions/{version['id']}/preview")
    assert draft.status_code==200
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code==200
    confirmed=client.get(f"/api/resume-versions/{version['id']}/preview")
    assert confirmed.status_code==200
    assert confirmed.headers["content-type"].startswith("text/html")
    for response in (draft,confirmed):
        body=response.text
        # 原始标签整体不出现：<script> 与 <img 一旦原样输出就会在预览端点执行/加载。
        assert "<script>" not in body and "<img" not in body
        # 可执行属性片段被 > 的转义切断，不能再闭合标签。
        assert "onerror=alert(1)>" not in body
        # 转义形式必须存在，证明确实走了模板自动转义而不是把内容整段删掉。
        assert "&lt;script&gt;" in body and "&gt;" in body
        # 引号也被转义：项目正文开头的双引号无法闭合属性。
        assert "&#34;&gt;&lt;img" in body
        # 求职意向里的 <b> 同样被转义；中文不能被转义破坏。
        assert "&lt;b&gt;简历&lt;/b&gt;" in body
        assert "中文正文保留" in body and "中文项目" in body
def test_task_claim_sets_lease_and_cancel():
    with SessionLocal() as session:
        task=Task(owner_id="local-owner",kind="test"); session.add(task); session.commit()
        claimed=claim(session); assert claimed.status=="running" and claimed.lease_until is not None
        response=client.post(f"/api/tasks/{claimed.id}/cancel"); assert response.status_code==200 and response.json()["cancel_requested"] is True

def test_matching_is_deterministic_and_keeps_unknown_out_of_score():
    resume = client.post("/api/resumes", json={"title":"Match"}).json(); rv = resume["versions"][0]
    client.put(f"/api/resume-versions/{rv['id']}/items", json={"revision":rv["revision"],"items":[{"item_type":"projects","data":{"tech":"JavaScript"}}]})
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
    saved = client.put(f"/api/resume-versions/{resume_version['id']}/items", json={"revision": resume_version["revision"], "items": [
        {"item_type": "project", "data": {"text": "使用 Python 构建任务系统"}, "position": 0}
    ]}).json()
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

def test_ai_mock_worker_applies_only_to_new_draft():
    resume = client.post("/api/resumes", json={"title":"AI"}).json(); version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type":"project","data":{"text":"原始事实"}},
        {"item_type":"project","data":{"text":"第二条事实"}},
        {"item_type":"project","data":{"text":"第三条事实"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    prepared = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids":[],"confirmed":False})
    assert prepared.status_code == 200
    assert client.post("/api/ai/runs", json={"preparation_id":prepared.json()["id"]}).status_code == 400
    prepared = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids":[item["id"] for item in saved["items"]],"confirmed":True}).json()
    assert prepared["scope"]["omitted_fields"] == ["contact", "original_file"]
    run = client.post("/api/ai/runs", json={"preparation_id":prepared["id"]}, headers={"Idempotency-Key":"mock-worker-e2e"}).json()
    assert run["status"] == "queued"
    assert run_once(client=MockDifyClient())
    run = client.get(f"/api/ai/runs/{run['id']}").json()
    suggestions = run["suggestions"]
    assert len(suggestions) == 3
    assert run["workflow_version"] == "suggest_v1" and run["duration_ms"] >= 0
    assert run["steps"][0]["step"] == "suggest_v1"
    assert all(step["step"] == "fact_audit_v1" for step in run["steps"][1:])
    assert all(suggestion["audit_status"] == "passed" for suggestion in suggestions)
    modified = client.post(f"/api/ai/suggestions/{suggestions[0]['id']}/decision", json={"decision":"modified"})
    assert modified.status_code == 400
    modified = client.post(f"/api/ai/suggestions/{suggestions[0]['id']}/decision", json={"decision":"modified","edited_text":"人工修改后的内容","fact_confirmed":True})
    assert modified.status_code == 200
    assert client.post(f"/api/ai/suggestions/{suggestions[1]['id']}/decision", json={"decision":"accepted"}).status_code == 200
    rejected = client.post(f"/api/ai/suggestions/{suggestions[2]['id']}/decision", json={"decision":"rejected"})
    assert rejected.status_code == 200
    decided = client.post(f"/api/ai/suggestions/{suggestions[0]['id']}/decision", json={"decision":"rejected"})
    assert decided.status_code == 400
    assert modified.json()["edited_text"] == "人工修改后的内容"
    draft = client.post("/api/ai/apply", json={"version_id":version["id"],"suggestion_ids":[suggestions[0]["id"],suggestions[1]["id"]]}).json()
    assert draft["status"] == "draft" and draft["id"] != version["id"]
    detail = client.get(f"/api/resumes/{resume['id']}").json()
    draft_detail = next(item for item in detail["versions"] if item["id"] == draft["id"])
    assert draft_detail["items"][0]["data"]["text"] == "人工修改后的内容"
    assert draft_detail["items"][1]["data"]["text"] == "第二条事实"
    assert client.post("/api/ai/apply", json={"version_id":version["id"],"suggestion_ids":[suggestions[0]["id"]]}).status_code == 400


def test_ai_new_fact_requires_explicit_confirmation_and_audit_block_fails_closed():
    resume=client.post("/api/resumes",json={"title":"Fact review"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[{"item_type":"project","data":{"text":"已确认经历"}}]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[saved["items"][0]["id"]],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation["id"]}).json()
    assert run_once(client=MockDifyClient())
    with SessionLocal() as session:
        suggestion = AISuggestion(run_id=run["id"], item_id=saved["items"][0]["id"], field="text", before_text="已确认经历", after_text="新增成果", rationale="r", evidence_ids=[saved["items"][0]["id"]], risk="high", fact_adding=True, audit_status="passed")
        session.add(suggestion); session.commit()
        try:
            decide(session,"local-owner",suggestion.id,"accepted",fact_confirmed=False)
            assert False, "未确认新增事实应拒绝接受"
        except ValueError as exc:
            assert str(exc) == "ai_fact_confirmation_required"
        suggestion.audit_status = "blocked"; session.commit()
        try:
            decide(session,"local-owner",suggestion.id,"accepted",fact_confirmed=True)
            assert False, "审计阻断建议不得接受"
        except ValueError as exc:
            assert str(exc) == "ai_blocked_by_audit"


def test_ai_failed_run_retry_uses_new_run_and_preserves_old_ledger():
    resume = client.post("/api/resumes",json={"title":"Retry"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[{"item_type":"project","data":{"text":"事实"}}]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[saved['items'][0]['id']],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation['id']}).json()
    with SessionLocal() as session:
        class FailingClient:
            def run(self, workflow, inputs):
                raise DifyError("ai_provider_error")
        run_ai(session,"local-owner",run["id"],client=FailingClient())
        retried_row=retry_run(session,"local-owner",run["id"],"retry-once")
        retry_id=retried_row.id
    retried=client.get(f"/api/ai/runs/{retry_id}").json()
    assert retried["id"] != run["id"] and retried["status"] == "queued"
    assert client.get(f"/api/ai/runs/{run['id']}").json()["status"] == "failed"
    # 本用例只验证重试会新增 queued run；不取消会把 queued 任务留在共享临时库，
    # 后续 run_once 可能先领取它，导致断言落到错误运行。
    # 移除条件：测试改为每个用例独立数据库/事务，或 run_once 支持按 run_id 限定。
    with SessionLocal() as session:
        cancelled = cancel_run(session, "local-owner", retry_id)
        # queued 取消是终态，账本必须同时有结束时间与耗时，不能只改状态。
        assert cancelled.finished_at is not None
        assert cancelled.duration_ms is not None and cancelled.duration_ms >= 0
    assert client.get(f"/api/ai/runs/{retry_id}").json()["status"] == "cancelled"

def test_ai_none_suggestion_cannot_be_accepted_or_applied():
    """场景：Mock 运行后把一条建议改成 none；预期接受 400、应用 400、只能拒绝，GET 返回 suggestion_type。"""
    resume=client.post("/api/resumes",json={"title":"None review"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"project","data":{"text":"第一条事实"}},
        {"item_type":"project","data":{"text":"第二条事实"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[item["id"] for item in saved["items"]],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation["id"]}).json()
    # 直接执行本次 run，避免 run_once 领取共享临时库中其他 queued 任务。
    with SessionLocal() as session:
        run_ai(session,"local-owner",run["id"],client=MockDifyClient())
    detail=client.get(f"/api/ai/runs/{run['id']}").json()
    # 前端后续要按 suggestion_type 识别 none，账本必须显式返回该字段。
    assert all("suggestion_type" in suggestion for suggestion in detail["suggestions"])
    target, other = detail["suggestions"][0], detail["suggestions"][1]
    with SessionLocal() as session:
        session.get(AISuggestion,target["id"]).suggestion_type="none"
        session.commit()
    accepted=client.post(f"/api/ai/suggestions/{target['id']}/decision",json={"decision":"accepted"})
    assert accepted.status_code==400 and accepted.json()["detail"]["code"]=="ai_none_not_acceptable"
    # apply 的 none 过滤是纵深防御：正常 decide 已挡住接受，这里直接写库模拟“历史遗留的已接受 none”。
    with SessionLocal() as session:
        session.get(AISuggestion,target["id"]).decision="accepted"
        session.commit()
    blocked=client.post("/api/ai/apply",json={"version_id":version["id"],"suggestion_ids":[target["id"]]})
    assert blocked.status_code==400 and blocked.json()["detail"]["code"]=="ai_suggestion_not_applicable"
    with SessionLocal() as session:
        session.get(AISuggestion,target["id"]).decision=None
        session.commit()
    assert client.post(f"/api/ai/suggestions/{target['id']}/decision",json={"decision":"rejected"}).status_code==200
    # 守卫只作用于 none 那条，其他建议仍可正常接受。
    assert client.post(f"/api/ai/suggestions/{other['id']}/decision",json={"decision":"accepted"}).status_code==200

def test_ai_none_from_mock_output_reaches_ledger_and_blocks_accept():
    """场景：Dify 输出第一条建议为 none；预期 run 成功、GET 与 DB 均保留 none，接受 400。"""
    resume=client.post("/api/resumes",json={"title":"None data link"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"project","data":{"text":"保留原文"}},
        {"item_type":"project","data":{"text":"第二条原文"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[item["id"] for item in saved["items"]],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation["id"]}).json()
    # 直接执行本次 run，避免 run_once 领取共享临时库中其他 queued 任务。
    with SessionLocal() as session:
        run_ai(session,"local-owner",run["id"],client=MockDifyClient(none_first_item=True))
    detail=client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"]=="succeeded"
    # 两条选中条目时 none_first_item 只改第一条，类型顺序必须是 [none, rewrite]，
    # 防止实现把 none 误扩散到所有建议或丢掉后续建议。
    assert [suggestion["suggestion_type"] for suggestion in detail["suggestions"]]==["none","rewrite"]
    target=detail["suggestions"][0]
    assert target["suggestion_type"]=="none"
    # 这条 DB 断言守住 services/ai.py 的落库赋值：漏写 suggestion_type 会退回模型默认 rewrite。
    with SessionLocal() as session:
        assert session.get(AISuggestion,target["id"]).suggestion_type=="none"
    accepted=client.post(f"/api/ai/suggestions/{target['id']}/decision",json={"decision":"accepted"})
    assert accepted.status_code==400 and accepted.json()["detail"]["code"]=="ai_none_not_acceptable"


def test_ai_blocked_none_reports_audit_block_before_none():
    """场景：建议同时 audit_status=blocked 且 suggestion_type=none；预期先报审计阻断，拒绝仍可记录。"""
    resume=client.post("/api/resumes",json={"title":"Blocked none"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"project","data":{"text":"保留原文"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[saved["items"][0]["id"]],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session,"local-owner",run["id"],client=MockDifyClient(none_first_item=True))
    detail=client.get(f"/api/ai/runs/{run['id']}").json()
    target=detail["suggestions"][0]
    with SessionLocal() as session:
        session.get(AISuggestion,target["id"]).audit_status="blocked"
        session.commit()
    accepted=client.post(f"/api/ai/suggestions/{target['id']}/decision",json={"decision":"accepted"})
    assert accepted.status_code==400 and accepted.json()["detail"]["code"]=="ai_blocked_by_audit"
    assert client.post(f"/api/ai/suggestions/{target['id']}/decision",json={"decision":"rejected"}).status_code==200
    # 拒绝是唯一可落库的决定，账本必须留下 rejected，而不是只在内存里改过。
    with SessionLocal() as session:
        assert session.get(AISuggestion,target["id"]).decision=="rejected"


def test_ai_apply_blocked_suggestion_reports_audit_block():
    """场景：手工把审计阻断建议置 accepted 后 apply；预期 400 ai_blocked_by_audit，正常集合仍 200。"""
    resume=client.post("/api/resumes",json={"title":"Apply blocked"}).json(); version=resume["versions"][0]
    saved=client.put(f"/api/resume-versions/{version['id']}/items",json={"revision":version["revision"],"items":[
        {"item_type":"project","data":{"text":"第一条事实"}},
        {"item_type":"project","data":{"text":"第二条事实"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation=client.post(f"/api/ai/preparations?version_id={version['id']}",json={"item_ids":[item["id"] for item in saved["items"]],"confirmed":True}).json()
    run=client.post("/api/ai/runs",json={"preparation_id":preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session,"local-owner",run["id"],client=MockDifyClient())
    detail=client.get(f"/api/ai/runs/{run['id']}").json()
    blocked, normal = detail["suggestions"][0], detail["suggestions"][1]
    # 绕过 decide 直接写库，模拟历史数据/手工改库留下的“已接受 blocked”：
    # 正常路径已由 decide 拦住，这里专门验证 apply 侧的第二道闸。
    with SessionLocal() as session:
        row=session.get(AISuggestion,blocked["id"])
        row.audit_status="blocked"; row.decision="accepted"; session.commit()
    response=client.post("/api/ai/apply",json={"version_id":version["id"],"suggestion_ids":[blocked["id"]]})
    assert response.status_code==400 and response.json()["detail"]["code"]=="ai_blocked_by_audit"
    # 同一运行中未被阻断的建议仍可应用，证明新错误码只拦截 blocked 子集。
    assert client.post(f"/api/ai/suggestions/{normal['id']}/decision",json={"decision":"accepted"}).status_code==200
    draft=client.post("/api/ai/apply",json={"version_id":version["id"],"suggestion_ids":[normal["id"]]})
    assert draft.status_code==200 and draft.json()["status"]=="draft"


def _ai_candidate(**overrides):
    """构造一条用于事实守卫单测的最小建议，只覆盖需要验证的字段。"""
    data = {
        "item_id": "itm_source",
        "field": "text",
        "suggestion_type": "rewrite",
        "before_text": "使用 Python 构建服务",
        "after_text": "使用 Python 构建服务",
        "rationale": "对齐岗位关键词。",
        "evidence_ids": ["itm_source"],
        "risk_level": "low",
        "fact_adding": False,
    }
    data.update(overrides)
    return SuggestionOut.model_validate(data)


def test_ai_guard_blocks_new_ascii_entity_not_in_source():
    """场景：after 新增来源中不存在的 Kubernetes；预期实体子集守卫阻断，不放行到审计/应用。"""
    source = [{"id": "itm_source", "data": {"text": "使用 Python 构建服务"}}]
    status, violations = _guard(_ai_candidate(after_text="使用 Python 与 Kubernetes 构建服务"), source)
    assert status == "blocked"
    assert violations[0]["code"] == "entity_not_in_source"
    assert violations[0]["field"] == "after_text"


def test_ai_guard_allows_ascii_entity_already_in_before_text():
    """场景：after 保留 before 中已有的 Python；预期守卫通过，不误伤原文实体。"""
    source = [{"id": "itm_source", "data": {"text": "使用 Python 构建服务"}}]
    status, violations = _guard(_ai_candidate(after_text="使用 Python 构建高可用服务"), source)
    assert status == "passed" and violations == []


def test_ai_guard_accepts_entity_from_evidence_item_text():
    """场景：after 引用同一 evidence 条目另一个字段里的 Kubernetes；预期通过。

    规则 5 的允许来源是 before_text + evidence_ids 条目文本，而不是只看 before_text。
    """
    source = [{"id": "itm_source", "data": {"title": "Kubernetes 平台", "text": "负责后端开发"}}]
    candidate = _ai_candidate(before_text="负责后端开发", after_text="负责后端开发，维护 Kubernetes 平台")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_ignores_case_and_word_internal_symbols():
    """场景：after 只有大小写变化与词内符号（Node.js/C++/C#/full-stack）；预期不误报。

    词元先 lower 归一，词内 . + # - 保留，所以这些技术名不会因大小写或符号被拆开。
    """
    text = "熟悉 Python、Node.js、C++、C# 与 full-stack 开发"
    source = [{"id": "itm_source", "data": {"text": text}}]
    candidate = _ai_candidate(before_text=text, after_text="熟悉 python、node.js、c++、c# 与 Full-Stack 开发")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_leaves_chinese_entity_to_semantic_audit():
    """场景：after 新增中文实体“某新公司”；预期本轮不阻断，由 A6 语义审计负责。

    这是当前明确的分工现状：确定性守卫只覆盖 ASCII 实体（技术/产品/证书名），
    中文公司/学校/证书名需要分词与语义判断，硬规则会误伤正常中文改写（docs/03 §10.3 规则 5）。
    """
    source = [{"id": "itm_source", "data": {"text": "负责后端开发"}}]
    candidate = _ai_candidate(before_text="负责后端开发", after_text="负责后端开发，任职某新公司")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_blocks_suggestion_item_outside_selected_snapshot():
    """场景：建议 item_id 不在本次选中条目（规则 6/7）；预期阻断，不能靠候选自报进入流程。"""
    source = [{"id": "itm_source", "data": {"text": "使用 Python"}}]
    candidate = _ai_candidate(item_id="itm_other", evidence_ids=["itm_other"], before_text="使用 Python", after_text="使用 Python")
    status, violations = _guard(candidate, source)
    assert status == "blocked"
    assert violations[0]["code"] == "ai_fact_violation"


def test_ai_guard_blocks_empty_after_text():
    """场景：before 有内容、after 为空或纯空白；预期按事实违规阻断，避免应用后写空 draft。"""
    source = [{"id": "itm_source", "data": {"text": "使用 Python 构建服务"}}]
    for after in ("", "   "):
        status, violations = _guard(_ai_candidate(after_text=after), source)
        assert status == "blocked"
        assert violations == [{"code": "ai_fact_violation", "field": "after_text", "message": "建议文本为空", "severity": "high"}]


def test_ai_guard_allows_english_rewrite_without_entity_false_positive():
    """场景：英文改写只引入 Led/development 等普通词；预期不被实体守卫误杀。"""
    source = [{"id": "itm_source", "data": {"text": "Developed backend service"}}]
    candidate = _ai_candidate(before_text="Developed backend service", after_text="Led development of backend services")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_collects_entities_from_nested_evidence_data():
    """场景：evidence 条目 data 的嵌套 list/dict 含 Kubernetes；预期递归收集后放行。"""
    source = [{"id": "itm_source", "data": {"text": "负责后端开发", "technologies": ["Kubernetes"], "bullets": [{"text": "维护 Kubernetes 平台"}]}}]
    candidate = _ai_candidate(before_text="负责后端开发", after_text="负责后端开发，维护 Kubernetes 平台")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_does_not_treat_non_strings_as_entities():
    """场景：data 里有 None/数字；预期不会用 str(None) 误收来源实体，新增 None 仍阻断。"""
    source = [{"id": "itm_source", "data": {"text": "负责后端开发", "note": None, "years": 3}}]
    candidate = _ai_candidate(before_text="负责后端开发", after_text="负责后端开发，使用 None 框架")
    status, violations = _guard(candidate, source)
    assert status == "blocked" and violations[0]["code"] == "entity_not_in_source"


def test_ai_guard_aliases_short_tech_names():
    """场景：after 把 JS/Postgres 展开为 JavaScript/PostgreSQL；预期别名归一后不误报。"""
    source = [{"id": "itm_source", "data": {"text": "熟悉 JS 与 Postgres"}}]
    candidate = _ai_candidate(before_text="熟悉 JS 与 Postgres", after_text="熟悉 JavaScript 与 PostgreSQL")
    status, violations = _guard(candidate, source)
    assert status == "passed" and violations == []


def test_ai_guard_blocks_entity_added_by_workflow_end_to_end():
    """场景：Mock 运行产出 after 新增 Kubernetes；预期建议 audit_status=blocked，接受 400。

    端到端锁定 fail-closed 链路：确定性守卫阻断 → 不进入 A6 → 落库 blocked →
    decide accepted 返回 ai_blocked_by_audit → apply 也不可用。
    """
    class EntityAddingClient(MockDifyClient):
        """在 Mock 夹具基础上给每条建议追加一个来源没有的 ASCII 实体。"""

        def run(self, workflow, inputs):
            result = super().run(workflow, inputs)
            if workflow == "suggest_v1":
                for suggestion in result["suggestions"]:
                    suggestion["after_text"] = suggestion["before_text"] + "，熟悉 Kubernetes"
            return result

    resume = client.post("/api/resumes", json={"title": "Entity guard"}).json(); version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "project", "data": {"text": "使用 Python 构建服务"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids": [saved["items"][0]["id"]], "confirmed": True}).json()
    run = client.post("/api/ai/runs", json={"preparation_id": preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session, "local-owner", run["id"], client=EntityAddingClient())
    detail = client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"] == "succeeded"
    target = detail["suggestions"][0]
    assert target["audit_status"] == "blocked"
    assert target["audit_report"]["violations"][0]["code"] == "entity_not_in_source"
    accepted = client.post(f"/api/ai/suggestions/{target['id']}/decision", json={"decision": "accepted"})
    assert accepted.status_code == 400 and accepted.json()["detail"]["code"] == "ai_blocked_by_audit"
    assert client.post("/api/ai/apply", json={"version_id": version["id"], "suggestion_ids": [target["id"]]}).status_code == 400


def test_ai_rule7_allows_multiple_fields_for_one_selected_item():
    """场景：1 个选中条目产出 title/text 两个不同字段的改写；预期按不同 item_id 计数放行。"""
    class TwoFieldClient(MockDifyClient):
        """把单条目输出替换为同一条目的两个字段建议。"""

        def run(self, workflow, inputs):
            result = super().run(workflow, inputs)
            if workflow == "suggest_v1":
                item = inputs["items"][0]
                result["suggestions"] = [
                    {"item_id": item["id"], "field": field, "suggestion_type": "rewrite", "before_text": item["data"][field], "after_text": item["data"][field], "rationale": "保留原文。", "evidence_ids": [item["id"]], "risk_level": "low", "fact_adding": False}
                    for field in ("title", "text")
                ]
            return result

    resume = client.post("/api/resumes", json={"title": "Rule7 fields"}).json(); version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "project", "data": {"title": "项目标题", "text": "项目正文"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids": [saved["items"][0]["id"]], "confirmed": True}).json()
    run = client.post("/api/ai/runs", json={"preparation_id": preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session, "local-owner", run["id"], client=TwoFieldClient())
    detail = client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"] == "succeeded"
    assert {suggestion["field"] for suggestion in detail["suggestions"]} == {"title", "text"}


def test_ai_rule7_blocks_duplicate_item_field_pair():
    """场景：同一 (item_id, field) 出现两条；预期整次 run failed，错误码 ai_fact_violation。"""
    class DuplicateClient(MockDifyClient):
        """把单条建议复制成两条，模拟模型重复输出。"""

        def run(self, workflow, inputs):
            result = super().run(workflow, inputs)
            if workflow == "suggest_v1":
                result["suggestions"] = result["suggestions"] * 2
            return result

    resume = client.post("/api/resumes", json={"title": "Rule7 duplicate"}).json(); version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "project", "data": {"text": "重复字段"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids": [saved["items"][0]["id"]], "confirmed": True}).json()
    run = client.post("/api/ai/runs", json={"preparation_id": preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session, "local-owner", run["id"], client=DuplicateClient())
    detail = client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"] == "failed" and detail["error_code"] == "ai_fact_violation"


def test_ai_rule7_blocks_suggestion_item_outside_selected_snapshot():
    """场景：输出建议引用未选中的 item_id；预期该建议被白名单阻断，run 仍成功。"""
    class GhostItemClient(MockDifyClient):
        """把建议的 item_id/evidence_ids 改成未选中条目。"""

        def run(self, workflow, inputs):
            result = super().run(workflow, inputs)
            if workflow == "suggest_v1":
                result["suggestions"][0]["item_id"] = "itm_not_selected"
                result["suggestions"][0]["evidence_ids"] = ["itm_not_selected"]
            return result

    resume = client.post("/api/resumes", json={"title": "Rule7 ghost"}).json(); version = resume["versions"][0]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": [
        {"item_type": "project", "data": {"text": "选中条目"}},
    ]}).json()
    client.post(f"/api/resume-versions/{version['id']}/confirm")
    preparation = client.post(f"/api/ai/preparations?version_id={version['id']}", json={"item_ids": [saved["items"][0]["id"]], "confirmed": True}).json()
    run = client.post("/api/ai/runs", json={"preparation_id": preparation["id"]}).json()
    with SessionLocal() as session:
        run_ai(session, "local-owner", run["id"], client=GhostItemClient())
    detail = client.get(f"/api/ai/runs/{run['id']}").json()
    assert detail["status"] == "succeeded"
    assert detail["suggestions"][0]["audit_status"] == "blocked"
    assert detail["suggestions"][0]["audit_report"]["violations"][0]["code"] == "ai_fact_violation"


def test_upload_sanitizes_path_traversal_filename():
    """场景：x-filename 带多层 Windows/Unix 路径穿越；预期 200、存储键纯随机、只新增预期文件。"""
    storage_root=settings.storage_dir
    for raw_name in (r"..\..\..\evil.md", "../../../evil.md"):
        before={p.name for p in storage_root.iterdir()} if storage_root.exists() else set()
        response=client.post("/api/files",headers={"x-filename":raw_name,"content-type":"text/markdown"},content=b"# safe")
        assert response.status_code==200
        with SessionLocal() as session:
            row=session.get(File,response.json()["id"]); key,stored_name=row.storage_key,row.filename
        # 展示名只保留 basename；存储键是 32 位 uuid hex，不含用户输入与路径分隔符。
        assert stored_name=="evil.md"
        assert "evil" not in key and ".." not in key and "/" not in key and "\\" not in key
        stored=storage_root/key
        assert stored.is_file() and stored.resolve().is_relative_to(storage_root.resolve())
        # 穿越目标（storage 根下的 evil.md）不得出现，且本次只应新增一个随机键文件。
        assert not (storage_root/"evil.md").exists()
        after={p.name for p in storage_root.iterdir()}
        assert after-before=={key}

def test_upload_rejects_invalid_magic_and_encoding():
    """场景：伪造 PDF/DOCX 魔数、非 UTF-8 与含 NUL 的 Markdown；预期统一 400 invalid_file 且不落盘、不建 File 行。"""
    def snapshot():
        with SessionLocal() as session:
            files=session.query(File).count()
        disk=len(list(settings.storage_dir.iterdir())) if settings.storage_dir.exists() else 0
        return files,disk
    before=snapshot()
    for name,body in (("fake.pdf",b"not a pdf"),("fake.docx",b"not a zip archive"),("bad-encoding.md",b"\xff\xfe\xfa"),("nul.md",b"abc\x00def")):
        response=client.post("/api/files",headers={"x-filename":name},content=body)
        assert response.status_code==400, name
        assert response.json()["detail"]["code"]=="invalid_file", name
    assert snapshot()==before

def test_upload_rejects_oversized_file():
    """场景：10MB+1 字节；预期 400 invalid_file，在写盘与提取之前拒绝。"""
    response=client.post("/api/files",headers={"x-filename":"big.md"},content=b"a"*(10*1024*1024+1))
    assert response.status_code==400
    assert response.json()["detail"]["code"]=="invalid_file"

def test_upload_truncation_validates_suffix_before_cutting():
    """场景：超长主干+合法后缀、超长非法后缀；预期前者截断仍保留 .md，后者不得被截断绕过。"""
    ok=client.post("/api/files",headers={"x-filename":"x"*300+".md"},content=b"# ok")
    assert ok.status_code==200
    assert ok.json()["filename"].endswith(".md") and len(ok.json()["filename"])<=120
    bypass=client.post("/api/files",headers={"x-filename":"x"*117+".md"+"y"*200},content=b"# no")
    assert bypass.status_code==400

def test_upload_mime_type_follows_extension_not_client_header():
    """场景：.md 却把 content-type 伪造成 text/html；预期落库 MIME 仍为 text/markdown。"""
    response=client.post("/api/files",headers={"x-filename":"note.md","content-type":"text/html"},content=b"# note")
    assert response.status_code==200
    assert response.json()["mime_type"]=="text/markdown"

def test_storage_path_rejects_non_leaf_keys():
    """场景：storage_path 收到空键/点/上级/带分隔符的键；预期拒绝，只允许单层文件名。"""
    from app.api.routes import storage_path
    for key in ("", ".", "..", "a/b", "a\\b"):
        with pytest.raises(ValueError):
            storage_path(key)
    assert storage_path("a"*32).name=="a"*32

def test_clean_filename_strips_controls_and_caps_length():
    """场景：文件名含控制字符与超长主干；预期控制字符被去掉、总长≤120 且保留扩展名。"""
    from app.api.routes import clean_filename
    assert clean_filename("a\x00b\nc.md", ".md")=="abc.md"
    long_name=clean_filename("x"*300+".md", ".md")
    assert len(long_name)<=120 and long_name.endswith(".md")
