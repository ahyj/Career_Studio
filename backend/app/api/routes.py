import hashlib
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from app.api.deps import db
from app.core.config import settings
from app.models import AIRun, File, FileText, Resume, ResumeVersion, Task, Job, JobVersion, JobRequirement, Match, AISuggestion, AIRunStep
from app.models.entities import now
from app.schemas.file import FileOut, TextOut
from app.schemas.resume import ItemsUpdateIn, ResumeCreate, ResumeOut, VersionOut
from app.schemas.matching import JobCreate, JobRequirementsIn, JobVersionUpdate, MatchCreate
from app.schemas.ai import ApplyIn, DecisionIn, PreparationIn, PreparationOut, RunCreateIn
from app.services.resumes import *
from app.services.matching import create_match, get_match, list_jobs, list_matches, list_resumes, serialize_match, update_job_version
from app.services.ai import apply_suggestions, cancel_run, decide, prepare, queue_run, retry_run, run_ai, run_mock
router=APIRouter(); owner=settings.owner_id
def err(code, status=400): raise HTTPException(status_code=status,detail={"code":code,"message":code})
@router.post("/files", response_model=FileOut)
def upload(request: Request, data: bytes = Body(...), session: Session=Depends(db)):
    filename=request.headers.get("x-filename", "upload.md"); suffix=Path(filename).suffix.lower()
    allowed={".pdf":"application/pdf",".docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",".md":"text/markdown"}
    if suffix not in allowed or len(data)>10*1024*1024: err("invalid_file")
    if suffix==".pdf" and not data.startswith(b"%PDF"): err("invalid_file_magic")
    digest=hashlib.sha256(data).hexdigest(); key=f"{uuid4()}-{filename}"; settings.storage_dir.mkdir(exist_ok=True); (settings.storage_dir/key).write_bytes(data)
    row=File(owner_id=owner,storage_key=key,filename=filename,mime_type=request.headers.get("content-type", allowed[suffix]),size=len(data),sha256=digest); session.add(row); session.flush()
    task=Task(owner_id=owner,kind="extract_file",payload={"file_id":row.id}); session.add(task); session.commit(); session.refresh(row)
    extract_file(session, row, task)
    return row
def extract_file(session, row, task):
    try:
        raw=(settings.storage_dir/row.storage_key).read_bytes()
        if row.filename.lower().endswith(".md"): text=raw.decode("utf-8")
        elif row.filename.lower().endswith(".pdf"):
            from pypdf import PdfReader
            text="\n".join(page.extract_text() or "" for page in PdfReader(str(settings.storage_dir/row.storage_key)).pages)
        else:
            from docx import Document
            text="\n".join(p.text for p in Document(str(settings.storage_dir/row.storage_key)).paragraphs)
        session.add(FileText(file_id=row.id,owner_id=owner,text=text,status="succeeded")); task.status="succeeded"; task.result={"file_id":row.id}; session.commit()
    except Exception:
        session.add(FileText(file_id=row.id,owner_id=owner,text="",status="failed",error_code="EXTRACTION_FAILED")); task.status="failed"; task.error_code="EXTRACTION_FAILED"; session.commit()
@router.get("/files/{fid}/text", response_model=TextOut)
def file_text(fid:str, session:Session=Depends(db)):
    row=session.query(FileText).filter_by(file_id=fid,owner_id=owner).order_by(FileText.created_at.desc()).first()
    if not row: err("text_not_found",404)
    return row
@router.get("/tasks/{tid}")
def task_status(tid:str, session:Session=Depends(db)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    return {"id":task.id,"kind":task.kind,"status":task.status,"attempt":task.attempt,"error_code":task.error_code}
@router.post("/tasks/{tid}/cancel")
def task_cancel(tid:str, session:Session=Depends(db)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    if task.status=="queued": task.status="cancelled"
    elif task.status=="running": task.cancel_requested=True
    session.commit(); return {"id":task.id,"status":task.status,"cancel_requested":task.cancel_requested}
@router.post("/tasks/{tid}/retry")
def task_retry(tid:str, session:Session=Depends(db)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    if task.status not in {"failed","cancelled"}: err("task_not_retryable")
    retry=Task(owner_id=owner,kind=task.kind,payload=task.payload,attempt=task.attempt+1); session.add(retry); session.commit(); return {"id":retry.id,"status":retry.status,"attempt":retry.attempt}
@router.post("/resumes", response_model=ResumeOut)
def create(payload:ResumeCreate, session:Session=Depends(db)): return create_resume(session,owner,payload.title)
@router.get("/resumes/{rid}", response_model=ResumeOut)
def read(rid:str, session:Session=Depends(db)):
    r=get_resume(session,owner,rid)
    if not r: err("resume_not_found",404)
    return r

@router.get("/resumes", response_model=list[ResumeOut])
def read_resumes(session: Session = Depends(db)):
    """列出当前所有者的简历，供岗位匹配选择版本。"""
    return list_resumes(session, owner)
@router.get("/resume-versions/{vid}/preview", response_class=HTMLResponse)
def preview(vid:str, session:Session=Depends(db)):
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    items="".join(f"<section><h3>{i.item_type}</h3><pre>{i.data}</pre></section>" for i in v.items if i.visible)
    return f"<!doctype html><html><body><main><h1>{v.title}</h1>{items}</main></body></html>"
@router.put("/resume-versions/{vid}/items", response_model=VersionOut)
def items(vid:str,payload:ItemsUpdateIn,session:Session=Depends(db)):
    """保存草稿条目：revision 不匹配返回 409，confirmed 版本保持 400 不可变。"""
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    try:return save_items(session,owner,v,payload.revision,payload.items)
    # 只有并发冲突映射 409；其余业务 ValueError（如 confirmed_version_immutable）仍是 400。
    except ValueError as e: err(str(e), 409 if str(e)=="revision_conflict" else 400)
@router.post("/resume-versions/{vid}/confirm", response_model=VersionOut)
def confirm_route(vid:str,session:Session=Depends(db)):
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    try:return confirm(session,v)
    except ValueError as e: err(str(e))
@router.post("/resume-versions/{vid}/restore", response_model=VersionOut)
def restore_route(vid:str,session:Session=Depends(db)):
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    return restore(session,owner,v)

@router.post("/jobs")
def create_job(payload: JobCreate, session: Session = Depends(db)):
    """创建岗位及其第一版可编辑 JD。"""
    job = Job(owner_id=owner, title=payload.title)
    version = JobVersion(owner_id=owner, number=1, title=payload.title, jd_text=payload.jd_text)
    job.versions = [version]; session.add(job); session.commit(); session.refresh(job)
    return {"id": job.id, "title": job.title, "versions": [{"id": version.id, "number": version.number, "status": version.status, "title": version.title, "jd_text": version.jd_text, "requirements": []}]}

@router.get("/jobs")
def read_jobs(session: Session = Depends(db)):
    """列出当前所有者的岗位版本和要求，供岗位编辑与匹配选择。"""
    return [{
        "id": job.id,
        "title": job.title,
        "versions": [{
            "id": version.id,
            "number": version.number,
            "status": version.status,
            "title": version.title,
            "jd_text": version.jd_text,
            "requirements": [{
                "id": requirement.id,
                "category": requirement.category,
                "text": requirement.text,
                "weight": requirement.weight,
                "required": requirement.required,
                "source_quote": requirement.source_quote,
                "source": requirement.source,
                "position": requirement.position,
            } for requirement in version.requirements],
        } for version in job.versions],
    } for job in list_jobs(session, owner)]

@router.put("/job-versions/{vid}")
def update_job(vid: str, payload: JobVersionUpdate, session: Session = Depends(db)):
    """更新草稿岗位的标题和原始 JD，确认版本拒绝修改。"""
    try:
        version = update_job_version(session, owner, vid, payload.title, payload.jd_text)
    except ValueError as exc:
        err(str(exc))
    return {"id": version.id, "title": version.title, "jd_text": version.jd_text, "status": version.status}

@router.put("/job-versions/{vid}/requirements")
def set_requirements(vid: str, payload: JobRequirementsIn, session: Session = Depends(db)):
    """仅在 JD 版本仍为草稿时替换岗位要求。"""
    version = session.query(JobVersion).filter_by(id=vid, owner_id=owner).first()
    if not version: err("job_version_not_found", 404)
    if version.status == "confirmed": err("confirmed_job_immutable")
    if any(r.weight < 1 or not r.text.strip() for r in payload.requirements): err("invalid_requirement")
    version.requirements.clear()
    for item in payload.requirements:
        version.requirements.append(JobRequirement(owner_id=owner, **item.model_dump()))
    session.commit()
    return {"id": version.id, "requirements": [{"id": r.id, "category": r.category, "text": r.text, "weight": r.weight, "required": r.required, "position": r.position} for r in version.requirements]}

@router.post("/job-versions/{vid}/confirm")
def confirm_job(vid: str, session: Session = Depends(db)):
    """锁定非空要求列表，保证后续匹配使用已审核输入。"""
    version = session.query(JobVersion).filter_by(id=vid, owner_id=owner).first()
    if not version: err("job_version_not_found", 404)
    if not version.requirements: err("job_has_no_requirements")
    version.status = "confirmed"; version.confirmed_at = now(); session.commit()
    return {"id": version.id, "status": version.status}

@router.post("/matches")
def match(payload: MatchCreate, session: Session = Depends(db)):
    """创建新报告；相同输入的历史报告保持不变。"""
    try:
        result = create_match(session, owner, payload.resume_version_id, payload.job_version_id)
    except ValueError as exc:
        err(str(exc))
    return serialize_match(session, result)

@router.get("/matches")
def match_history(job_version_id: str | None = None, resume_version_id: str | None = None, session: Session = Depends(db)):
    """返回当前所有者的追加式匹配历史，可按岗位或简历版本筛选。"""
    return list_matches(session, owner, job_version_id, resume_version_id)

@router.get("/matches/{mid}")
def match_report(mid: str, session: Session = Depends(db)):
    """仅返回属于当前本地用户的匹配报告。"""
    report = get_match(session, owner, mid)
    if not report: err("match_not_found", 404)
    return report

@router.post("/ai/preparations", response_model=PreparationOut)
def create_preparation(version_id: str, payload: PreparationIn, session: Session = Depends(db)):
    """创建发送前快照；未勾选确认时只保存，不允许运行。"""
    try: return prepare(session, owner, version_id, payload.item_ids, payload.confirmed, payload.match_id, payload.include_contact)
    except ValueError as exc: err(str(exc))

@router.post("/ai/runs")
def create_ai_run(payload: RunCreateIn, request: Request, session: Session = Depends(db)):
    """创建 queued AI 任务；真实调用只由 Worker 执行。"""
    try:
        run = queue_run(session, owner, payload.preparation_id, request.headers.get("Idempotency-Key"))
        return serialize_ai_run(session, run)
    except ValueError as exc: err(str(exc))

def serialize_ai_run(session, run):
    """返回运行账本和审核所需元数据，不返回 Dify 密钥或正文日志。"""
    suggestions = session.query(AISuggestion).filter_by(run_id=run.id).all()
    steps = session.query(AIRunStep).filter_by(run_id=run.id).order_by(AIRunStep.step_no).all()
    return {
        "id": run.id,
        "status": run.status,
        "provider": run.provider,
        "deployment": settings.dify_deployment,
        "workflow_version": run.workflow_version,
        "duration_ms": run.duration_ms,
        "error_code": run.error_code,
        "questions": run.questions,
        "no_suggestion": run.no_suggestion,
        "steps": [{"step_no": step.step_no, "step": step.step, "workflow_version": step.workflow_version, "status": step.status, "duration_ms": step.duration_ms, "error_code": step.error_code} for step in steps],
        "suggestions": [{"id": s.id, "item_id": s.item_id, "field": s.field, "before": s.before_text, "after": s.after_text, "rationale": s.rationale, "evidence_ids": s.evidence_ids, "risk": s.risk, "fact_adding": s.fact_adding, "audit_status": s.audit_status, "audit_report": s.audit_report, "decision": s.decision, "edited_text": s.edited_text, "fact_confirmed": s.fact_confirmed, "applied_version_id": s.applied_version_id} for s in suggestions],
    }

@router.get("/ai/runs/{run_id}")
def read_ai_run(run_id: str, session: Session = Depends(db)):
    """按所有者读取 AI 运行账本和逐条建议。"""
    run = session.query(AIRun).filter_by(id=run_id, owner_id=owner).first()
    if not run: err("ai_run_not_found", 404)
    return serialize_ai_run(session, run)

@router.post("/ai/runs/{run_id}/cancel")
def cancel_ai_run(run_id: str, session: Session = Depends(db)):
    try: return serialize_ai_run(session, cancel_run(session, owner, run_id))
    except ValueError as exc: err(str(exc))

@router.post("/ai/runs/{run_id}/retry")
def retry_ai_run(run_id: str, request: Request, session: Session = Depends(db)):
    try: return serialize_ai_run(session, retry_run(session, owner, run_id, request.headers.get("Idempotency-Key")))
    except ValueError as exc: err(str(exc))

@router.post("/ai/suggestions/{sid}/decision")
def decide_suggestion(sid: str, payload: DecisionIn, session: Session = Depends(db)):
    """记录接受、修改或拒绝，不自动应用建议。"""
    try: return decide(session, owner, sid, payload.decision, payload.edited_text, payload.fact_confirmed).__dict__
    except ValueError as exc: err(str(exc))

@router.post("/ai/apply")
def apply_ai(payload: ApplyIn, session: Session = Depends(db)):
    """只创建新 draft，不覆盖基础版本或 confirmed 版本。"""
    try: return apply_suggestions(session, owner, payload.version_id, payload.suggestion_ids)
    except ValueError as exc: err(str(exc))
