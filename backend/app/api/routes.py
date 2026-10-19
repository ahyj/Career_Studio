import hashlib
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from app.api.deps import db
from app.core.config import settings
from app.models import File, FileText, Resume, ResumeVersion, Task
from app.schemas.file import FileOut, TextOut
from app.schemas.resume import ResumeCreate, ResumeOut, VersionOut
from app.schemas.common import ItemIn
from app.services.resumes import *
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
@router.get("/resume-versions/{vid}/preview", response_class=HTMLResponse)
def preview(vid:str, session:Session=Depends(db)):
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    items="".join(f"<section><h3>{i.item_type}</h3><pre>{i.data}</pre></section>" for i in v.items if i.visible)
    return f"<!doctype html><html><body><main><h1>{v.title}</h1>{items}</main></body></html>"
@router.put("/resume-versions/{vid}/items", response_model=VersionOut)
def items(vid:str,payload:list[ItemIn],session:Session=Depends(db)):
    v=session.query(ResumeVersion).filter_by(id=vid,owner_id=owner).first()
    if not v: err("version_not_found",404)
    try:return save_items(session,owner,v,payload)
    except ValueError as e: err(str(e))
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
