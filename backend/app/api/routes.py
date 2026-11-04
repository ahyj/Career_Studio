import hashlib
from pathlib import Path
from urllib.parse import quote, unquote
from uuid import uuid4
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy.orm import Session
from app.api.deps import db
from app.api.auth_deps import current_owner, current_user
from app.core.config import settings
from app.integrations.dify import DifyError
from app.models import AIRun, Application, Document, File, FileText, Resume, Task, Job, JobVersion, JobRequirement, Match, AISuggestion, AIRunStep, TemplateVersion, User, Notification
from app.models.entities import now
from app.schemas.file import FileOut, TextOut, TextUpdateIn
from app.schemas.auth import ChangePasswordIn, DeleteAccountIn, LoginIn, RegisterIn, UserOut
from app.schemas.resume import ItemsUpdateIn, PreviewRenderIn, ResumeCreate, ResumeOut, ResumeRename, VersionOut
from app.schemas.matching import JobCreate, JobRequirementsIn, JobVersionUpdate, MatchCreate
from app.schemas.ai import AITestIn, ApplyIn, DecisionIn, PreparationIn, PreparationOut, RunCreateIn
from app.schemas.document import DocumentCreateIn, DocumentOut
from app.schemas.application import ApplicationCreateIn, ApplicationNotesIn, ApplicationOut, ApplicationStatusIn
from app.schemas.cover_letter import CoverLetterOut, CoverLetterUpdateIn
from app.schemas.interview_prep import InterviewPrepOut, InterviewPrepUpdateIn
from app.schemas.compare_summary import CompareSummaryIn
from app.schemas.profile_completion import ProfileDraftIn
from app.schemas.batch import BatchJobsIn, BatchMatchIn
from app.schemas.admin import UserStatusIn
from app.schemas.version import VersionCreateIn
from app.services import auth as auth_service
from app.services import account as account_service
from app.services import admin as admin_service
from app.services import notifications as notification_service
from app.services import recycle as recycle_service
from app.services.storage import storage_path
from app.services.compare import compare_matches, diff_resume_versions, render_match_markdown
from app.services.compare_summary import summarize_comparison
from app.services.batch import create_jobs_batch, match_batch
from app.services.job_versions import active_job_version, create_version as create_job_version, diff_versions, list_versions
from app.services.resumes import *
from app.services.matching import clean_company, clean_jd_image, create_match, get_match, list_jobs, list_matches, list_resumes, serialize_match, update_job_version
from app.services.ai import apply_suggestions, cancel_run, decide, prepare, queue_run, retry_run, run_ai, run_mock
from app.services.documents import create_document, get_document, list_published_templates
from app.services.applications import create_application, get_application, list_applications, serialize_application, update_notes, update_status
from app.services import cover_letters as cover_letter_service
from app.services import interview_preps as interview_prep_service
from app.services import profile_completion as profile_completion_service
from app.services.application_stats import application_stats
from app.services.application_export import export_rows as application_export_rows, to_csv as applications_to_csv, to_xlsx as applications_to_xlsx
from app.services.jd_extract import extract_requirements as extract_jd_requirements
from app.services.render import render_html, render_preview
from app.services.resume_docx import build_resume_docx
from app.services.resume_extract import create_resume_draft_from_text
from app.services.match_pdf import render_match_pdf
from app.services.overview import ai_settings as app_ai_settings, meta as app_meta, overview as app_overview, test_ai_connection
router=APIRouter()
def err(code, status=400): raise HTTPException(status_code=status,detail={"code":code,"message":code})

# 版本级接口统一错误映射：父简历/岗位进回收站后一律 404（不泄露存在性），
# 其余业务错误仍 400；revision_conflict 等特例由调用方单独映射。
_VERSION_NOT_FOUND={"version_not_found","resume_version_not_found","job_version_not_found"}
def err_version(exc):
    code=str(exc)
    err(code, 404 if code in _VERSION_NOT_FOUND else 400)

# 求职信错误映射：不存在/越权统一 404；版本未确认、非 draft、来源非法等业务错误 400。
_COVER_LETTER_NOT_FOUND={"application_not_found","version_not_found","job_version_not_found","cover_letter_not_found"}
def err_cover_letter(exc):
    code=str(exc)
    err(code, 404 if code in _COVER_LETTER_NOT_FOUND else 400)

# 面试准备错误映射：不存在/越权统一 404；版本未确认、非 draft、证据非法等业务错误 400。
_INTERVIEW_PREP_NOT_FOUND={"application_not_found","version_not_found","job_version_not_found","interview_prep_not_found"}
def err_interview_prep(exc):
    code=str(exc)
    err(code, 404 if code in _INTERVIEW_PREP_NOT_FOUND else 400)

# ---- V1.1 认证（FUT-02）：公开注册/登录；会话 Cookie HttpOnly、SameSite=Lax。 ----
def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_days * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        path="/",
    )

@router.post("/auth/register", response_model=UserOut)
def auth_register(payload: RegisterIn, session: Session = Depends(db)):
    """允许公开注册；首个账号为 admin，之后为 user。"""
    try:
        return UserOut.from_user(auth_service.register(session, payload.username, payload.password))
    except auth_service.AuthError as exc:
        err(str(exc))

@router.post("/auth/login", response_model=UserOut)
def auth_login(payload: LoginIn, request: Request, response: Response, session: Session = Depends(db)):
    try:
        user, token = auth_service.login(session, payload.username, payload.password, request.client.host if request.client else "")
    except auth_service.AuthError as exc:
        status = 429 if str(exc) == "auth_rate_limited" else 401
        err(str(exc), status)
    _set_session_cookie(response, token)
    return UserOut.from_user(user)

@router.post("/auth/logout")
def auth_logout(request: Request, response: Response, session: Session = Depends(db)):
    auth_service.logout(session, request.cookies.get(settings.auth_cookie_name))
    response.delete_cookie(settings.auth_cookie_name, path="/")
    return {"status": "ok"}

@router.get("/auth/me", response_model=UserOut)
def auth_me(user: User = Depends(current_user)):
    return UserOut.from_user(user)

@router.post("/auth/change-password")
def auth_change_password(payload: ChangePasswordIn, response: Response, user: User = Depends(current_user), session: Session = Depends(db)):
    """改密后撤销其他会话（当前会话也撤销），前端应重新登录。"""
    try:
        auth_service.change_password(session, user, payload.old_password, payload.new_password)
    except auth_service.AuthError as exc:
        err(str(exc), 400)
    response.delete_cookie(settings.auth_cookie_name, path="/")
    return {"status": "password_changed"}


# 上传白名单与上限集中定义：扩展名决定 MIME 与后续魔数校验分支，避免三处各写一份。
ALLOWED_UPLOADS={".pdf":"application/pdf",".docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",".md":"text/markdown"}
MAX_UPLOAD_BYTES=10*1024*1024
MAX_FILENAME_LENGTH=120

def clean_filename(raw: str, suffix: str) -> str:
    """把客户端传来的 x-filename 清洗成可安全落库展示的纯文件名。

    为什么先取 basename：客户端可能把完整路径（含 / 或 \\）塞进请求头，
    若原样拼进存储路径就会形成路径穿越；存储层只应看到文件名本身。
    为什么要去控制字符并 strip 首尾空白/点：换行、NUL 等控制字符会污染日志和
    响应头，首尾的点和空格在 Windows 上会被系统静默裁剪，导致下载名与展示名不一致。
    suffix 由调用方先用“原始 basename”校验后再传入：如果先截断再取后缀，
    超长的非法后缀（如 `x.md` + 200 个 y）会被截断成合法 `.md` 从而绕过校验。
    """
    name=raw.replace("\\","/").rsplit("/",1)[-1]
    name="".join(ch for ch in name if ch.isprintable()).strip(" .")
    if len(name)>MAX_FILENAME_LENGTH:
        keep=MAX_FILENAME_LENGTH-len(suffix)
        name=name[:keep]+suffix if keep>0 else ""
    return name

def validate_upload(suffix: str, data: bytes) -> None:
    """按扩展名校验魔数/结构，避免仅凭扩展名就把任意内容写入存储。

    PDF 只认 `%PDF-`；DOCX 是 ZIP 容器，只认 `PK\\x03\\x04`；MD 必须能按 UTF-8
    解码且不含 NUL 字节，否则后续提取会得到乱码或二进制污染。
    """
    if suffix==".pdf": ok=data.startswith(b"%PDF-")
    elif suffix==".docx": ok=data.startswith(b"PK\x03\x04")
    else:
        try:
            data.decode("utf-8")
            ok=b"\x00" not in data
        except UnicodeDecodeError: ok=False
    if not ok: err("invalid_file")

@router.post("/files", response_model=FileOut)
def upload(request: Request, data: bytes = Body(...), session: Session=Depends(db), owner: str = Depends(current_owner)):
    raw_name=unquote(request.headers.get("x-filename", "upload.md"))
    # 后缀先用原始 basename 校验，再清洗/截断，避免超长非法后缀被截成合法后缀。
    raw_base=raw_name.replace("\\","/").rsplit("/",1)[-1]
    suffix=Path(raw_base).suffix.lower()
    if suffix not in ALLOWED_UPLOADS: err("invalid_file")
    filename=clean_filename(raw_name, suffix)
    if not filename or Path(filename).suffix.lower()!=suffix or len(data)>MAX_UPLOAD_BYTES: err("invalid_file")
    validate_upload(suffix, data)
    digest=hashlib.sha256(data).hexdigest()
    # 存储键纯随机，绝不拼接原文件名；客户端文件名只留在 files.filename 供展示。
    key=uuid4().hex
    try: target=storage_path(key)
    except ValueError: err("invalid_file")
    settings.storage_dir.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
    # mime_type 以扩展名白名单为准，不信任客户端 content-type，避免落库 text/html 等错配值。
    row=File(owner_id=owner,storage_key=key,filename=filename,mime_type=ALLOWED_UPLOADS[suffix],size=len(data),sha256=digest); session.add(row); session.flush()
    # 用户已确认 OCR 仅支持 PDF；上传仍先做原生提取，扫描版 PDF 再手动提交 OCR。
    task=Task(owner_id=owner,kind="extract_file",payload={"file_id":row.id}); session.add(task); session.commit(); session.refresh(row)
    extract_file(session, row, task)
    return row

@router.post("/files/{fid}/ocr")
def start_ocr(fid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """为 PDF 创建 OCR 任务；仅支持 PDF，图片上传已按用户决定关闭。"""
    row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if row is None:
        err("file_not_found", 404)
    if Path(row.filename).suffix.lower() != ".pdf":
        err("ocr_unsupported_type")
    task = Task(owner_id=owner, kind="ocr", payload={"file_id": row.id})
    session.add(task)
    session.commit()
    session.refresh(task)
    return {"id": task.id, "kind": task.kind, "status": task.status}

def extract_file(session, row, task):
    """同步提取文本；owner 一律取文件自身归属，避免任何请求级全局变量。"""
    owner = row.owner_id
    try:
        # 读取同样走 storage_path：历史数据或异常键也不能越出存储根目录。
        path=storage_path(row.storage_key); raw=path.read_bytes()
        if row.filename.lower().endswith(".md"): text=raw.decode("utf-8")
        elif row.filename.lower().endswith(".pdf"):
            # 原生 PDF 用 pymupdf 按版面排序提取，避免 pypdf 在多栏/模板上出现内容顺序错乱；
            # 失败再退回 pypdf，保证老环境仍可提取。
            try:
                import pymupdf
                with pymupdf.open(str(path)) as document:
                    text="\n".join(page.get_text("text", sort=True) for page in document)
            except Exception:
                from pypdf import PdfReader
                text="\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
        else:
            from docx import Document
            text="\n".join(p.text for p in Document(str(path)).paragraphs)
        session.add(FileText(file_id=row.id,owner_id=owner,text=text,status="succeeded")); task.status="succeeded"; task.result={"file_id":row.id}; session.commit()
    except Exception:
        session.add(FileText(file_id=row.id,owner_id=owner,text="",status="failed",error_code="EXTRACTION_FAILED")); task.status="failed"; task.error_code="EXTRACTION_FAILED"; session.commit()
@router.get("/files")
def list_files(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """资料库列表：返回文件名/大小/提取状态，不返回正文；正文走 /files/{id}/text。"""
    rows = session.query(File).filter_by(owner_id=owner).filter(File.deleted_at.is_(None)).order_by(File.created_at.desc()).limit(200).all()
    latest_text = {}
    for row in session.query(FileText).filter_by(owner_id=owner).order_by(FileText.created_at.desc()).all():
        latest_text.setdefault(row.file_id, row)
    return [
        {
            "id": row.id,
            "filename": row.filename,
            "mime_type": row.mime_type,
            "size": row.size,
            "created_at": row.created_at,
            "text_status": latest_text.get(row.id).status if row.id in latest_text else "pending",
            "text_error": latest_text.get(row.id).error_code if row.id in latest_text else None,
        }
        for row in rows
    ]

@router.get("/files/{fid}/text", response_model=TextOut)
def file_text(fid:str, kind: str | None = None, session:Session=Depends(db), owner: str = Depends(current_owner)):
    # 回收站里的文件不能再读正文：列表已隐藏，单条接口也必须一致，避免绕过 UI。
    file_row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if not file_row: err("text_not_found",404)
    query = session.query(FileText).filter_by(file_id=fid, owner_id=owner)
    if kind: query = query.filter(FileText.kind == kind)
    row=query.order_by(FileText.created_at.desc()).first()
    if not row: err("text_not_found",404)
    return row

@router.put("/files/{fid}/text", response_model=TextOut)
def update_file_text(fid: str, payload: TextUpdateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """保存用户校正后的 OCR 文本；只追加新 FileText，不覆盖原识别记录，便于追溯。"""
    file_row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if file_row is None: err("file_not_found", 404)
    row = FileText(file_id=fid, owner_id=owner, text=payload.text, status="succeeded", kind="ocr", warnings=[])
    session.add(row); session.commit(); session.refresh(row)
    return row

@router.post("/files/{fid}/resume-draft")
def resume_draft(fid: str, title: str | None = None, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """OCR 校正文本 / 原文件文本 → 结构化简历草稿：只新建 draft，不自动确认、不改已有简历。

    优先读最新 kind=ocr 的文本（校正后的结果），没有 OCR 记录时退回最新文本；
    文本为空或解析不出任何条目都返回 400，且不创建半成品简历。
    title 可选：从简历页上传 PDF 时用文件名作为简历名，避免被解析出的姓名改写。
    """
    file_row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if file_row is None: err("file_not_found", 404)
    row = (session.query(FileText).filter_by(file_id=fid, owner_id=owner, kind="ocr")
           .order_by(FileText.created_at.desc()).first())
    if row is None:
        row = (session.query(FileText).filter_by(file_id=fid, owner_id=owner)
               .order_by(FileText.created_at.desc()).first())
    if row is None or not (row.text or "").strip(): err("resume_text_empty")
    try:
        resume, version, warnings = create_resume_draft_from_text(
            session, owner, row.text, Path(file_row.filename).stem
        )
    except ValueError as exc: err(str(exc))
    if title is not None and title.strip():
        # 文件名是用户明确的命名意图：覆盖“解析姓名（OCR 草稿）”，并同步版本标题。
        clean_title = title.strip()[:200]
        resume.title = clean_title
        version.title = clean_title
        session.commit()
    return {
        "resume_id": resume.id,
        "version_id": version.id,
        "item_count": len(version.items),
        "warnings": warnings,
    }

@router.delete("/files/{fid}")
def delete_file(fid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-06：文件移入回收站；列表与正文接口随即隐藏。"""
    try:
        return recycle_service.soft_delete(session, owner, "file", fid)
    except ValueError as exc:
        err(str(exc), 404)

@router.get("/files/{fid}/download")
def download_file(fid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """下载资料库文件作为投递附件；只提供 PDF（简历附件的约定格式）。

    与其它文件接口一致：owner 隔离、回收站文件不可下载（否则等于绕过回收站）。
    文件名按原文件名返回；非 ASCII 文件名用 RFC 5987 的 filename* 编码，
    ASCII fallback 保证老客户端也能保存，不会出现中文乱码。
    """
    row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if row is None: err("file_not_found", 404)
    if Path(row.filename).suffix.lower() != ".pdf": err("file_not_pdf")
    try: path = storage_path(row.storage_key)
    except ValueError: err("file_not_found", 404)
    if not path.exists(): err("file_not_found", 404)
    headers = {
        "Content-Disposition": f"attachment; filename=\"resume.pdf\"; filename*=UTF-8''{quote(row.filename, safe='')}",
    }
    return FileResponse(path, media_type="application/pdf", headers=headers)

@router.get("/files/{fid}/view")
def view_file_pdf(fid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """在浏览器内联查看简历 PDF（不是下载）；下载仍走 /download。"""
    row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if row is None: err("file_not_found", 404)
    if Path(row.filename).suffix.lower() != ".pdf": err("file_not_pdf")
    try: path = storage_path(row.storage_key)
    except ValueError: err("file_not_found", 404)
    if not path.exists(): err("file_not_found", 404)
    headers = {"Content-Disposition": f"inline; filename=\"resume.pdf\"; filename*=UTF-8''{quote(row.filename, safe='')}"}
    return FileResponse(path, media_type="application/pdf", headers=headers)

@router.get("/files/{fid}/preview.png")
def preview_file_png(fid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """投递卡片用：把 PDF 简历附件第一页渲染成 PNG 缩略图。

    为什么不存缩略图文件：附件可能很多，按需渲染 + 浏览器缓存更简单；只读第一页、
    2 倍清晰度，足够卡片展示。原始 PDF 仍通过 /download 打开。
    """
    row = session.query(File).filter_by(id=fid, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if row is None: err("file_not_found", 404)
    if Path(row.filename).suffix.lower() != ".pdf": err("file_not_pdf")
    try: path = storage_path(row.storage_key)
    except ValueError: err("file_not_found", 404)
    if not path.exists(): err("file_not_found", 404)
    try:
        import pymupdf
        with pymupdf.open(str(path)) as document:
            page = document.load_page(0)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            data = pixmap.tobytes("png")
    except Exception:
        err("file_preview_failed")
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})

@router.get("/tasks")
def list_tasks(limit: int = 20, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """最近任务（上传提取/AI/PDF）；只给状态与错误码，不返回正文。"""
    limit = min(100, max(1, limit))
    rows = session.query(Task).filter_by(owner_id=owner).order_by(Task.created_at.desc()).limit(limit).all()
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "status": row.status,
            "attempt": row.attempt,
            "error_code": row.error_code,
            "created_at": row.created_at,
        }
        for row in rows
    ]

@router.get("/tasks/{tid}")
def task_status(tid:str, session:Session=Depends(db), owner: str = Depends(current_owner)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    return {"id":task.id,"kind":task.kind,"status":task.status,"attempt":task.attempt,"error_code":task.error_code}
@router.post("/tasks/{tid}/cancel")
def task_cancel(tid:str, session:Session=Depends(db), owner: str = Depends(current_owner)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    previous_status = task.status
    if task.status=="queued": task.status="cancelled"
    elif task.status=="running": task.cancel_requested=True
    # 排队任务直接取消也是真实终态变化；Worker 不会再领取它，所以通知必须在这里补写。
    notification_service.notify_terminal(session, task, previous_status)
    session.commit(); return {"id":task.id,"status":task.status,"cancel_requested":task.cancel_requested}
@router.post("/tasks/{tid}/retry")
def task_retry(tid:str, session:Session=Depends(db), owner: str = Depends(current_owner)):
    task=session.query(Task).filter_by(id=tid,owner_id=owner).first()
    if not task: err("task_not_found",404)
    if task.status not in {"failed","cancelled"}: err("task_not_retryable")
    retry=Task(owner_id=owner,kind=task.kind,payload=task.payload,attempt=task.attempt+1); session.add(retry); session.commit(); return {"id":retry.id,"status":retry.status,"attempt":retry.attempt}
@router.post("/resumes", response_model=ResumeOut)
def create(payload:ResumeCreate, session:Session=Depends(db), owner: str = Depends(current_owner)): return create_resume(session,owner,payload.title)
@router.get("/resumes/{rid}", response_model=ResumeOut)
def read(rid:str, session:Session=Depends(db), owner: str = Depends(current_owner)):
    r=get_resume(session,owner,rid)
    if not r: err("resume_not_found",404)
    return r

@router.delete("/resumes/{rid}")
def delete_resume(rid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-06：移入回收站（软删除），返回删除时间与 7 天后过期时间。"""
    try:
        return recycle_service.soft_delete(session, owner, "resume", rid)
    except ValueError as exc:
        err(str(exc), 404)

@router.post("/resumes/{rid}/copy", response_model=ResumeOut)
def copy_resume_route(rid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """复制简历：只复制最新版本为一份新草稿，供列表「复制」入口使用。"""
    try:
        return copy_resume(session, owner, rid)
    except ValueError as exc:
        err(str(exc), 404)

@router.patch("/resumes/{rid}", response_model=ResumeOut)
def rename_resume_route(rid: str, payload: ResumeRename, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """重命名简历：只改显示名，不触碰版本正文/状态。"""
    try:
        return rename_resume(session, owner, rid, payload.title)
    except ValueError as exc:
        err(str(exc), 400)

@router.get("/resumes", response_model=list[ResumeOut])
def read_resumes(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """列出当前所有者的简历，供岗位匹配选择版本。"""
    return list_resumes(session, owner)


def _preview_options(font_size: float | None, font_family: str | None, line_height: float | None, margin_mm: int | None) -> dict:
    """把 query 参数收敛成渲染 options：只透传显式给出的值，缺省交给渲染器兜底。"""
    options = {}
    if font_size is not None:
        options["font_size"] = font_size
    if font_family:
        options["font_family"] = font_family
    if line_height is not None:
        options["line_height"] = line_height
    if margin_mm is not None:
        options["margin_mm"] = margin_mm
    return options


def _resolve_template_version(session: Session, template_version_id: str | None, allow_unpublished: bool = False) -> TemplateVersion:
    """按 ID 取模板版本；缺省用第一条已发布模板，错误码沿用文档链路约定。

    allow_unpublished 只给已存在的简历预览/导出用：2026-11-03 模板墙换成参考项目 9 套后，
    旧简历 layout 里引用的旧模板版本会被标记为不再发布；历史简历仍要能打开预览、导出历史
    文档，所以显式引用 ID 时放宽发布检查，但新建文档/新选模板仍只能选已发布版本。
    """
    if not template_version_id:
        published = list_published_templates(session)
        if not published:
            err("template_not_found")
        return session.get(TemplateVersion, published[0]["version_id"])
    template_version = session.get(TemplateVersion, template_version_id)
    if template_version is None:
        err("template_not_found")
    if not template_version.published and not allow_unpublished:
        err("template_not_published")
    return template_version


@router.get("/resume-versions/{vid}/preview", response_class=HTMLResponse)
def preview(
    vid: str,
    template_version_id: str | None = None,
    font_size: float | None = None,
    font_family: str | None = None,
    line_height: float | None = None,
    margin_mm: int | None = None,
    session: Session = Depends(db),
    owner: str = Depends(current_owner),
):
    """返回模板渲染的 HTML 预览（前端 iframe 直接加载）。

    为什么允许 draft：编辑器需要边改边看；预览是只读投影，不改变草稿状态，
    也不落库。PDF/DOCX 仍只接受 confirmed，导出闸门在各自端点里。
    为什么转义由模板负责：预览端点可被浏览器直接打开（不经过 iframe sandbox），
    不能假设外层有兜底；Jinja 自动转义保证简历正文里的 <script> 只作为文本出现。
    """
    try:
        version = active_resume_version(session, owner, vid)
    except ValueError as exc:
        err_version(exc)
    template_version = _resolve_template_version(session, template_version_id, allow_unpublished=True)
    options = _preview_options(font_size, font_family, line_height, margin_mm)
    try:
        html = render_html(version, template_version, options, allow_draft=True)
    except ValueError as exc:
        err(str(exc))
    return HTMLResponse(html)
@router.post("/resume-versions/{vid}/preview-html", response_class=HTMLResponse)
def preview_html(vid: str, payload: PreviewRenderIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """用请求体里的未保存条目渲染实时预览（不写库、不涨 revision）。

    为什么用请求体条目而不是先保存：编辑器 120ms 防抖预览发生在保存之前，
    先 PUT 再渲染会让每次输入都落库、revision 递增，还可能把半成品写进版本历史；
    这里 items 只作为本次投影输入，与已保存预览共用 render_html/project_resume 管线。
    draft/confirmed 都可渲染：预览只读；PDF/DOCX 的确认闸门不受影响。
    """
    try:
        version = active_resume_version(session, owner, vid)
    except ValueError as exc:
        err_version(exc)
    template_version = _resolve_template_version(session, payload.template_version_id, allow_unpublished=True)
    try:
        html = render_html(version, template_version, payload.options, allow_draft=True, items=payload.items)
    except ValueError as exc:
        err(str(exc))
    return HTMLResponse(html)
@router.get("/resume-versions/{vid}/diff/{other_id}")
def resume_version_diff(vid: str, other_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-04：两个简历版本的条目级 diff（只读）。"""
    try:
        return diff_resume_versions(session, owner, vid, other_id)
    except ValueError as exc:
        err(str(exc), 404)

@router.put("/resume-versions/{vid}/items", response_model=VersionOut)
def items(vid:str,payload:ItemsUpdateIn,session:Session=Depends(db), owner: str = Depends(current_owner)):
    """保存草稿条目：revision 不匹配返回 409，confirmed 版本保持 400 不可变。"""
    try: v=active_resume_version(session,owner,vid)
    except ValueError as exc: err_version(exc)
    try:return save_items(session,owner,v,payload.revision,payload.items)
    # 只有并发冲突映射 409；其余业务 ValueError（如 confirmed_version_immutable）仍是 400。
    except ValueError as e: err(str(e), 409 if str(e)=="revision_conflict" else 400)
@router.post("/resume-versions/{vid}/confirm", response_model=VersionOut)
def confirm_route(vid:str,session:Session=Depends(db), owner: str = Depends(current_owner)):
    try: v=active_resume_version(session,owner,vid)
    except ValueError as exc: err_version(exc)
    try:return confirm(session,v)
    except ValueError as e: err(str(e))
@router.post("/resume-versions/{vid}/restore", response_model=VersionOut)
def restore_route(vid:str,session:Session=Depends(db), owner: str = Depends(current_owner)):
    try: v=active_resume_version(session,owner,vid)
    except ValueError as exc: err_version(exc)
    return restore(session,owner,v)

@router.post("/jobs")
def create_job(payload: JobCreate, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """创建岗位及其第一版可编辑 JD。"""
    job = Job(owner_id=owner, title=payload.title, company=clean_company(payload.company))
    version = JobVersion(owner_id=owner, number=1, title=payload.title, jd_text=payload.jd_text, jd_image=clean_jd_image(payload.jd_image))
    job.versions = [version]; session.add(job); session.commit(); session.refresh(job)
    return {"id": job.id, "title": job.title, "company": job.company or "", "versions": [{"id": version.id, "number": version.number, "status": version.status, "title": version.title, "jd_text": version.jd_text, "jd_image": version.jd_image or "", "requirements": []}]}

@router.post("/jobs/batch")
def batch_jobs(payload: BatchJobsIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-14：批量创建岗位草稿，逐条返回成功/失败。"""
    try:
        return create_jobs_batch(session, owner, [item.model_dump() for item in payload.jobs])
    except ValueError as exc:
        err(str(exc), 400)

@router.get("/jobs")
def read_jobs(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """列出当前所有者的岗位版本和要求，供岗位编辑与匹配选择。"""
    return [{
        "id": job.id,
        "title": job.title,
        # NULL = 旧数据/未填写，序列化成空串，前端不必区分 null。
        "company": job.company or "",
        "versions": [{
            "id": version.id,
            "number": version.number,
            "status": version.status,
            "title": version.title,
            "jd_text": version.jd_text,
            "jd_image": version.jd_image or "",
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

@router.delete("/jobs/{job_id}")
def delete_job(job_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-06：岗位移入回收站；其版本/要求保留，恢复后继续可用。"""
    try:
        return recycle_service.soft_delete(session, owner, "job", job_id)
    except ValueError as exc:
        err(str(exc), 404)

@router.get("/jobs/{job_id}/versions")
def job_versions(job_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-03：岗位版本历史（只读，按版本号升序）。"""
    try:
        return list_versions(session, owner, job_id)
    except ValueError as exc:
        err(str(exc), 404)

@router.post("/jobs/{job_id}/versions")
def create_job_version_route(job_id: str, payload: VersionCreateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-03：从旧版显式新建一个 draft；同一 job 同时只允许一个 draft。"""
    try:
        return create_job_version(session, owner, job_id, payload.from_version_id)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) in {"job_not_found", "job_version_not_found"} else 400)

@router.put("/job-versions/{vid}")
def update_job(vid: str, payload: JobVersionUpdate, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """更新草稿岗位的标题和原始 JD，确认版本拒绝修改。"""
    try:
        version = update_job_version(session, owner, vid, payload.title, payload.jd_text, payload.company, payload.jd_image)
    except ValueError as exc:
        err_version(exc)
    return {"id": version.id, "title": version.title, "jd_text": version.jd_text, "status": version.status,
            "company": version.job.company or "", "jd_image": version.jd_image or ""}

@router.put("/job-versions/{vid}/requirements")
def set_requirements(vid: str, payload: JobRequirementsIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """仅在 JD 版本仍为草稿时替换岗位要求。"""
    try: version = active_job_version(session, owner, vid)
    except ValueError as exc: err_version(exc)
    if version.status == "confirmed": err("confirmed_job_immutable")
    if any(r.weight < 1 or not r.text.strip() for r in payload.requirements): err("invalid_requirement")
    version.requirements.clear()
    # 先 flush 删除旧行：job_requirements 有 (job_version_id, position) 唯一约束，
    # 同一事务里先插新行会与尚未删除的旧行撞唯一键（SQLite/PostgreSQL 都一样）。
    session.flush()
    for item in payload.requirements:
        version.requirements.append(JobRequirement(owner_id=owner, **item.model_dump()))
    session.commit()
    return {"id": version.id, "requirements": [{"id": r.id, "category": r.category, "text": r.text, "weight": r.weight, "required": r.required, "position": r.position} for r in version.requirements]}

@router.post("/job-versions/{vid}/confirm")
def confirm_job(vid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """锁定非空要求列表，保证后续匹配使用已审核输入。"""
    try: version = active_job_version(session, owner, vid)
    except ValueError as exc: err_version(exc)
    if not version.requirements: err("job_has_no_requirements")
    version.status = "confirmed"; version.confirmed_at = now(); session.commit()
    return {"id": version.id, "status": version.status}

@router.post("/job-versions/{vid}/extract-requirements")
def extract_requirements_route(vid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """WF-02：AI 抽取要求候选；不落库，用户审核后走现有保存接口。"""
    try:
        output, workflow_version = extract_jd_requirements(session, owner, vid)
    except ValueError as exc:
        err_version(exc)
    except Exception as exc:  # DifyError 的 code 用于前端提示，不返回模型正文
        err(getattr(exc, "code", "ai_provider_error"))
    return {
        "requirements": [item.model_dump() for item in output.requirements],
        "ambiguities": output.ambiguities,
        "warnings": output.warnings,
        "workflow_version": workflow_version,
    }

@router.get("/job-versions/{vid}/diff/{other_id}")
def job_version_diff(vid: str, other_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-03：两个岗位版本的 JD/要求差异；两侧都必须属于当前 owner。"""
    try:
        return diff_versions(session, owner, vid, other_id)
    except ValueError as exc:
        err(str(exc), 404)

@router.post("/matches")
def match(payload: MatchCreate, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """创建新报告；相同输入的历史报告保持不变。"""
    try:
        result = create_match(session, owner, payload.resume_version_id, payload.job_version_id)
    except ValueError as exc:
        err_version(exc)
    return serialize_match(session, result)

@router.get("/matches")
def match_history(job_version_id: str | None = None, resume_version_id: str | None = None, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """返回当前所有者的追加式匹配历史，可按岗位或简历版本筛选。"""
    return list_matches(session, owner, job_version_id, resume_version_id)

@router.post("/matches/batch")
def batch_matches(payload: BatchMatchIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-14：同一简历批量匹配；失败项不拖累其他。"""
    try:
        return match_batch(session, owner, payload.resume_version_id, payload.job_version_ids)
    except ValueError as exc:
        err_version(exc)

@router.get("/matches/compare")
def compare_match_reports(ids: str = "", session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-04：2–3 个匹配报告的只读对比。"""
    try:
        return compare_matches(session, owner, ids.split(","))
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "match_not_found" else 400)

@router.post("/matches/compare-summary")
def compare_summary_route(payload: CompareSummaryIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-04 可选 AI 摘要：只读对比文字，不改分数/报告；未配置时 fail-closed。"""
    try:
        summary, workflow_version, run_id = summarize_comparison(session, owner, payload.ids)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "match_not_found" else 400)
    except Exception as exc:
        err(getattr(exc, "code", "ai_provider_error"))
    return {**summary.model_dump(), "workflow_version": workflow_version, "run_id": run_id}

@router.get("/matches/{mid}/export.md")
def export_match_markdown(mid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-04：把已有匹配报告导出为 Markdown 附件。"""
    try:
        content = render_match_markdown(session, owner, mid)
    except ValueError as exc:
        err(str(exc), 404)
    return Response(content=content, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="match-report.md"'})

@router.get("/matches/{mid}/export.pdf")
def export_match_pdf(mid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-04：把已有匹配报告导出为只读 PDF；不重算分数、不落库。

    不存在/越权统一 404 match_not_found；渲染失败（浏览器不可用等）返回
    500 match_pdf_failed，避免把内部异常堆栈暴露给前端。
    """
    try:
        data, pages = render_match_pdf(session, owner, mid)
    except ValueError as exc:
        if str(exc) == "match_not_found": err("match_not_found", 404)
        err("match_pdf_failed", 500)
    except Exception:
        err("match_pdf_failed", 500)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="match-report.pdf"', "X-Page-Count": str(pages)},
    )

@router.get("/matches/{mid}/profile-questions")
def profile_questions(mid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-13：把匹配报告的缺口转成具体问题；只读，不写任何数据。"""
    try:
        return profile_completion_service.generate_profile_questions(session, owner, mid)
    except ValueError as exc:
        err(str(exc), 404)


@router.post("/matches/{mid}/profile-draft")
def profile_draft(mid: str, payload: ProfileDraftIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-13：用户回答生成新简历草稿；原 confirmed 不变，也不自动确认。"""
    try:
        return profile_completion_service.create_profile_draft(
            session, owner, mid, [answer.model_dump() for answer in payload.answers]
        )
    except ValueError as exc:
        code = str(exc)
        # 匹配/源版本不存在或越权统一 404；空答案等业务错误 400。
        err(code, 404 if code in {"match_not_found", "version_not_found"} else 400)


@router.get("/matches/{mid}")
def match_report(mid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """仅返回属于当前本地用户的匹配报告。"""
    report = get_match(session, owner, mid)
    if not report: err("match_not_found", 404)
    return report

@router.post("/ai/preparations", response_model=PreparationOut)
def create_preparation(version_id: str, payload: PreparationIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """创建发送前快照；未勾选确认时只保存，不允许运行。"""
    try: return prepare(session, owner, version_id, payload.item_ids, payload.confirmed, payload.match_id, payload.include_contact)
    except ValueError as exc: err_version(exc)

@router.post("/ai/runs")
def create_ai_run(payload: RunCreateIn, request: Request, session: Session = Depends(db), owner: str = Depends(current_owner)):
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
        "model": run.model,
        "prompt_set_version": run.prompt_set_version,
        "input_hash": run.input_hash,
        "tokens": run.tokens,
        "engine_run_id": run.engine_run_id,
        "duration_ms": run.duration_ms,
        "error_code": run.error_code,
        "questions": run.questions,
        "no_suggestion": run.no_suggestion,
        "steps": [{"step_no": step.step_no, "step": step.step, "workflow_version": step.workflow_version, "status": step.status, "duration_ms": step.duration_ms, "error_code": step.error_code} for step in steps],
        "suggestions": [{"id": s.id, "item_id": s.item_id, "field": s.field, "suggestion_type": s.suggestion_type, "before": s.before_text, "after": s.after_text, "rationale": s.rationale, "evidence_ids": s.evidence_ids, "risk": s.risk, "fact_adding": s.fact_adding, "audit_status": s.audit_status, "audit_report": s.audit_report, "decision": s.decision, "decided_at": s.decided_at, "edited_text": s.edited_text, "fact_confirmed": s.fact_confirmed, "applied_version_id": s.applied_version_id} for s in suggestions],
    }

@router.get("/ai/runs/{run_id}")
def read_ai_run(run_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按所有者读取 AI 运行账本和逐条建议。"""
    run = session.query(AIRun).filter_by(id=run_id, owner_id=owner).first()
    if not run: err("ai_run_not_found", 404)
    return serialize_ai_run(session, run)

@router.post("/ai/runs/{run_id}/cancel")
def cancel_ai_run(run_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    try: return serialize_ai_run(session, cancel_run(session, owner, run_id))
    except ValueError as exc: err(str(exc))

@router.post("/ai/runs/{run_id}/retry")
def retry_ai_run(run_id: str, request: Request, session: Session = Depends(db), owner: str = Depends(current_owner)):
    try: return serialize_ai_run(session, retry_run(session, owner, run_id, request.headers.get("Idempotency-Key")))
    except ValueError as exc: err(str(exc))

@router.post("/ai/suggestions/{sid}/decision")
def decide_suggestion(sid: str, payload: DecisionIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """记录接受、修改或拒绝，不自动应用建议。"""
    try: return decide(session, owner, sid, payload.decision, payload.edited_text, payload.fact_confirmed).__dict__
    except ValueError as exc: err(str(exc))

@router.post("/ai/apply")
def apply_ai(payload: ApplyIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """只创建新 draft，不覆盖基础版本或 confirmed 版本。"""
    try: return apply_suggestions(session, owner, payload.version_id, payload.suggestion_ids)
    except ValueError as exc: err_version(exc)

# ===== Step 5 文档渲染 =====

@router.get("/templates")
def templates(session: Session = Depends(db)):
    """列出已发布模板版本；模板全局内置，不区分 owner。"""
    return list_published_templates(session)

@router.post("/resume-versions/{vid}/documents", response_model=DocumentOut)
def create_resume_document(vid: str, payload: DocumentCreateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """为 confirmed 版本提交 PDF 渲染任务；真正渲染由 Worker 异步执行。"""
    try:
        document = create_document(session, owner, vid, payload.template_version_id, payload.options)
        # documents 与 task 分两次提交：create_document 已校验并落库，任务失败可重试，
        # 不会出现“文档记录缺失但任务在跑”的孤儿任务。
        session.add(Task(owner_id=owner, kind="document_render", payload={"document_id": document.id}))
        session.commit()
        session.refresh(document)
        return document
    except ValueError as exc: err_version(exc)

@router.get("/documents", response_model=list[DocumentOut])
def list_documents(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按创建时间倒序列出当前用户的文档历史。"""
    return session.query(Document).filter_by(owner_id=owner).order_by(Document.created_at.desc()).all()

@router.get("/documents/{did}", response_model=DocumentOut)
def read_document(did: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    document = get_document(session, owner, did)
    if not document: err("document_not_found", 404)
    return document

@router.get("/documents/{did}/pdf")
def download_document(did: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """下载 ready 文档的 PDF；未完成返回 409，避免前端拿到半成品。"""
    document = get_document(session, owner, did)
    if not document: err("document_not_found", 404)
    if document.status != "ready" or not document.file_id: err("document_not_ready", 409)
    file_row = session.get(File, document.file_id)
    # 生成文件被移入回收站后不再提供下载，避免通过文档接口绕过回收站。
    if file_row is None or file_row.deleted_at is not None: err("document_file_missing", 404)
    path = storage_path(file_row.storage_key)
    if not path.exists(): err("document_file_missing", 404)
    return FileResponse(path, media_type="application/pdf", filename=file_row.filename)

@router.get("/resume-versions/{vid}/preview.pdf")
def preview_pdf(vid: str, template_version_id: str | None = None, font_size: float | None = None, margin_mm: int | None = None, font_family: str | None = None, line_height: float | None = None, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """预览=PDF：复用正式渲染器但不写 documents/files，保证预览与导出同源。"""
    if not template_version_id:
        published = list_published_templates(session)
        if not published: err("template_not_found")
        template_version_id = published[0]["version_id"]
    options = {}
    if font_size is not None:
        options["font_size"] = font_size
    if margin_mm is not None:
        options["margin_mm"] = margin_mm
    if font_family:
        options["font_family"] = font_family
    if line_height is not None:
        options["line_height"] = line_height
    try:
        data, pages = render_preview(session, owner, vid, template_version_id, options)
    except ValueError as exc: err_version(exc)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=\"preview.pdf\"", "X-Page-Count": str(pages)},
    )

# 文档导出 MIME 固定：DOCX 是 ZIP 容器，客户端靠这个 type 触发“用 Word 打开”。
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/resume-versions/{vid}/docx")
def download_resume_docx(vid: str, template_version_id: str | None = None, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """导出通用单栏 DOCX；只接受 confirmed + 归属版本。

    template_version_id 只做存在性/发布校验：DOCX 是通用单栏，不复刻 6 套版式
    （契约 §4 的明确限制），模板参数留着是为了和前端预览选择保持一致。
    文件名按 RFC 5987 编码：中文标题直接拼进 Content-Disposition 会变乱码；
    fallback 文件名用 ASCII，老客户端也能保存。
    """
    try:
        version = active_resume_version(session, owner, vid)
    except ValueError as exc:
        err_version(exc)
    if version.status != "confirmed":
        err("confirmed_version_required")
    _resolve_template_version(session, template_version_id, allow_unpublished=True)
    data = build_resume_docx(version)
    filename = f"resume-{(version.title or '').strip() or 'resume'}.docx"
    headers = {
        "Content-Disposition": f"attachment; filename=\"resume.docx\"; filename*=UTF-8''{quote(filename, safe='')}",
    }
    return Response(content=data, media_type=DOCX_MIME, headers=headers)


# ===== Step 6 投递 =====

@router.post("/applications", response_model=ApplicationOut)
def create_application_route(payload: ApplicationCreateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """创建投递：可只填来源/公司/JD 等记录内容（2026-11-04 起不强制岗位与简历），
    也可像旧客户端一样传 job_version_id + resume_version_id 固定引用版本与 PDF。"""
    try:
        application = create_application(
            session,
            owner,
            payload.job_version_id,
            payload.resume_version_id,
            payload.document_id,
            payload.channel,
            payload.notes,
            payload.applied_at,
            source=payload.source,
            company=payload.company,
            jd_mode=payload.jd_mode,
            jd_text=payload.jd_text,
            jd_image=payload.jd_image,
            resume_file_id=payload.resume_file_id,
            greeting=payload.greeting,
            intro=payload.intro,
            status=payload.status,
        )
    except ValueError as exc: err(str(exc))
    return serialize_application(application)

@router.get("/applications", response_model=list[ApplicationOut])
def list_applications_route(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按创建时间倒序列出投递记录（含事件历史）。"""
    return [serialize_application(application) for application in list_applications(session, owner)]

@router.post("/applications/export")
def export_applications(format: str = "csv", session: Session = Depends(db), owner: str = Depends(current_owner)):
    """V1.5 FUT-10：导出当前账号投递元数据；不写文件、不返回备注/正文。"""
    rows = application_export_rows(session, owner)
    if format == "xlsx":
        content = applications_to_xlsx(rows)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        suffix = "xlsx"
    elif format == "csv":
        content = applications_to_csv(rows)
        media = "text/csv; charset=utf-8"
        suffix = "csv"
    else:
        err("invalid_export_format", 400)
    return Response(content=content, media_type=media, headers={"Content-Disposition": f'attachment; filename="applications.{suffix}"'})

@router.get("/applications/stats")
def application_stats_route(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """V1.5 FUT-10：只读投递漏斗/渠道/阶段耗时；不返回备注/正文。"""
    return application_stats(session, owner)

# ===== V1.5 FUT-11 求职信 =====
# 顺序要求：必须写在 /applications/{aid} 之前，先声明更具体的子路径，
# 避免未来调整成通配路由时被单条投递路由抢先匹配。

@router.post("/applications/{aid}/cover-letters", response_model=CoverLetterOut)
def generate_cover_letter_route(aid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按投递固定引用的 confirmed 版本生成 draft 求职信；每次调用新增一条历史。"""
    try:
        row = cover_letter_service.generate_cover_letter(session, owner, aid)
    except ValueError as exc:
        err_cover_letter(exc)
    return cover_letter_service.serialize_cover_letter(row)


@router.get("/applications/{aid}/cover-letters", response_model=list[CoverLetterOut])
def list_cover_letters_route(aid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """某条投递的求职信历史，最新在前；投递不存在/越权 404。"""
    try:
        rows = cover_letter_service.list_cover_letters(session, owner, aid)
    except ValueError as exc:
        err_cover_letter(exc)
    return [cover_letter_service.serialize_cover_letter(row) for row in rows]


@router.get("/cover-letters/{lid}/export.md")
def export_cover_letter(lid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """FUT-11：导出 Markdown；只读，不改变草稿状态。"""
    row = cover_letter_service.get_cover_letter(session, owner, lid)
    if row is None:
        err("cover_letter_not_found", 404)
    content = cover_letter_service.export_cover_letter_markdown(row)
    return Response(content=content, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="cover-letter.md"'})

@router.get("/cover-letters/{lid}", response_model=CoverLetterOut)
def read_cover_letter(lid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按 owner 读取单份求职信；不存在/越权 404。"""
    row = cover_letter_service.get_cover_letter(session, owner, lid)
    if row is None:
        err("cover_letter_not_found", 404)
    return cover_letter_service.serialize_cover_letter(row)


@router.patch("/cover-letters/{lid}", response_model=CoverLetterOut)
def update_cover_letter_route(lid: str, payload: CoverLetterUpdateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """只允许编辑 draft 的标题/全文/段落；段落来源必须是该投递版本的条目/要求。"""
    try:
        row = cover_letter_service.update_cover_letter(
            session,
            owner,
            lid,
            payload.title,
            payload.content,
            [paragraph.model_dump() for paragraph in payload.paragraphs] if payload.paragraphs is not None else None,
        )
    except ValueError as exc:
        err_cover_letter(exc)
    return cover_letter_service.serialize_cover_letter(row)


# ===== V1.5 FUT-12 面试准备 =====
# 顺序要求：必须写在 /applications/{aid} 之前，先声明更具体的子路径，
# 避免未来调整成通配路由时被单条投递路由抢先匹配。

@router.post("/applications/{aid}/interview-preps", response_model=InterviewPrepOut)
def generate_interview_prep_route(aid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按投递固定引用的 confirmed 版本生成 draft 面试准备；每次调用新增一条历史。"""
    try:
        row = interview_prep_service.generate_interview_prep(session, owner, aid)
    except ValueError as exc:
        err_interview_prep(exc)
    return interview_prep_service.serialize_interview_prep(row)


@router.get("/applications/{aid}/interview-preps", response_model=list[InterviewPrepOut])
def list_interview_preps_route(aid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """某条投递的面试准备历史，最新在前；投递不存在/越权 404。"""
    try:
        rows = interview_prep_service.list_interview_preps(session, owner, aid)
    except ValueError as exc:
        err_interview_prep(exc)
    return [interview_prep_service.serialize_interview_prep(row) for row in rows]


@router.get("/interview-preps/{pid}", response_model=InterviewPrepOut)
def read_interview_prep(pid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """按 owner 读取单份面试准备；不存在/越权 404。"""
    row = interview_prep_service.get_interview_prep(session, owner, pid)
    if row is None:
        err("interview_prep_not_found", 404)
    return interview_prep_service.serialize_interview_prep(row)


@router.patch("/interview-preps/{pid}", response_model=InterviewPrepOut)
def update_interview_prep_route(pid: str, payload: InterviewPrepUpdateIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """只允许编辑 draft 的问题/缺口；证据 ID 必须是该投递版本的条目/要求。"""
    try:
        row = interview_prep_service.update_interview_prep(
            session,
            owner,
            pid,
            [question.model_dump() for question in payload.questions] if payload.questions is not None else None,
            payload.weaknesses,
        )
    except ValueError as exc:
        err_interview_prep(exc)
    return interview_prep_service.serialize_interview_prep(row)


@router.get("/applications/{aid}", response_model=ApplicationOut)
def read_application(aid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    application = get_application(session, owner, aid)
    if not application: err("application_not_found", 404)
    return serialize_application(application)

@router.patch("/applications/{aid}", response_model=ApplicationOut)
def patch_application(aid: str, payload: ApplicationNotesIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """编辑投递备注（可选字段）；状态修改仍走 /status。"""
    try:
        application = update_notes(session, owner, aid, payload.notes)
    except ValueError as exc:
        err(str(exc), 404)
    return serialize_application(application)


# 投递状态更新同时接受 PUT 与 POST：投递页按“更新资源字段”用 PUT，旧客户端/旧脚本
# 仍用 POST；两个方法指向同一实现，保证状态机只有一份。
@router.post("/applications/{aid}/status", response_model=ApplicationOut)
@router.put("/applications/{aid}/status", response_model=ApplicationOut)
def update_application_status(aid: str, payload: ApplicationStatusIn, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """状态机：正向可跳级、不可回退；拒绝/主动终止可从任意未终结状态进入；事件只追加。"""
    try:
        application = update_status(session, owner, aid, payload.status, payload.note)
    except ValueError as exc: err(str(exc))
    return serialize_application(application)

# ===== Step 7 工作台/设置 =====

@router.get("/notifications")
def list_notifications_route(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """只返回当前账号最近 50 条通知摘要，不返回业务正文。"""
    rows = notification_service.list_notifications(session, owner)
    return [{"id": row.id, "kind": row.kind, "title": row.title, "body": row.body, "read_at": row.read_at, "created_at": row.created_at} for row in rows]

@router.post("/notifications/read-all")
def read_all_notifications(session: Session = Depends(db), owner: str = Depends(current_owner)):
    return {"updated": notification_service.mark_all_read(session, owner)}

@router.post("/notifications/{nid}/read")
def read_notification(nid: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    row = notification_service.mark_read(session, owner, nid)
    if row is None:
        err("notification_not_found", 404)
    return {"id": row.id, "read_at": row.read_at}

@router.get("/overview")
def overview(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """工作台概览：只返回计数、状态与最近投递，不返回简历/JD 正文。"""
    return app_overview(session, owner)

@router.get("/meta")
def meta():
    """设置/关于页：Dify 配置是否就绪 + 隐私边界 + 版本；不下发密钥。"""
    return app_meta()

@router.get("/settings/ai")
def ai_settings():
    """AI 只读设置：env-only，只报就绪度/workflow 映射，不返回 Key。"""
    return app_ai_settings()

@router.post("/settings/ai/test")
def test_ai_workflow(payload: AITestIn, owner: str = Depends(current_owner)):
    """连接测试：只请求 Dify /parameters，不发送简历/JD 等业务数据。

    未配置 → 400 ai_disabled；workflow 未登记 → 400 ai_workflow_unavailable；
    网络/超时/鉴权失败 → 502 ai_connection_failed。
    """
    try:
        return test_ai_connection(payload.workflow)
    except DifyError as exc:
        err(exc.code, 502 if exc.code == "ai_connection_failed" else 400)

def _require_admin(user: User = Depends(current_user)) -> User:
    """管理员接口统一守卫；普通用户不暴露“是否知道用户存在”的细节。"""
    if user.role != "admin":
        err("admin_required", 403)
    return user


@router.get("/admin/users")
def admin_users(user: User = Depends(_require_admin), session: Session = Depends(db)):
    """只返回账号元数据，绝不下发密码哈希。"""
    return admin_service.list_users(session)


@router.patch("/admin/users/{uid}/status")
def admin_user_status(uid: str, payload: UserStatusIn, user: User = Depends(_require_admin), session: Session = Depends(db)):
    try:
        return admin_service.set_user_disabled(session, user, uid, payload.disabled)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "user_not_found" else 400)


@router.post("/admin/users/{uid}/reset-password")
def admin_reset_password(uid: str, user: User = Depends(_require_admin), session: Session = Depends(db)):
    try:
        return admin_service.reset_password(session, user, uid)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "user_not_found" else 400)


@router.get("/admin/audit-events")
def admin_audit_events(limit: int = 100, user: User = Depends(_require_admin), session: Session = Depends(db)):
    return admin_service.list_audit_events(session, limit)


@router.get("/admin/backups")
def admin_backups(user: User = Depends(_require_admin)):
    return admin_service.backups_status()

# ===== V1.1 Batch C：回收站（FUT-06）与账号数据（FUT-07） =====

@router.get("/recycle-bin")
def recycle_bin(session: Session = Depends(db), owner: str = Depends(current_owner)):
    """当前账号回收站：三类已删除对象的标题与过期时间，按删除时间倒序。"""
    return recycle_service.list_items(session, owner)

@router.post("/recycle-bin/{kind}/{object_id}/restore")
def restore_recycled(kind: str, object_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """恢复回收站对象；不存在/越权 404，唯一键冲突 400。"""
    try:
        return recycle_service.restore(session, owner, kind, object_id)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "not_found" else 400)

@router.post("/recycle-bin/{kind}/{object_id}/purge")
def purge_recycled(kind: str, object_id: str, session: Session = Depends(db), owner: str = Depends(current_owner)):
    """彻底删除；被投递/文档引用时返回 400 object_in_use。"""
    try:
        return recycle_service.purge(session, owner, kind, object_id)
    except ValueError as exc:
        err(str(exc), 404 if str(exc) == "not_found" else 400)

@router.get("/account/export")
def export_account(session: Session = Depends(db), owner: str = Depends(current_owner), user: User = Depends(current_user)):
    """导出当前账号数据 ZIP：JSON 元数据 + 上传文件，不加密、不含密钥/内部路径。"""
    data = account_service.export_account(session, user)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="career-studio-export.zip"'},
    )

@router.post("/account/export-jobs")
def create_export_job(session: Session = Depends(db), user: User = Depends(current_user)):
    """异步导出：只创建任务，ZIP 由 Worker 生成；避免大账号阻塞请求线程。"""
    task = Task(owner_id=user.id, kind="account_export", payload={})
    session.add(task); session.commit(); session.refresh(task)
    return {"id": task.id, "kind": task.kind, "status": task.status}


@router.get("/account/export-jobs/{tid}")
def read_export_job(tid: str, session: Session = Depends(db), user: User = Depends(current_user)):
    task = session.query(Task).filter_by(id=tid, owner_id=user.id, kind="account_export").first()
    if task is None:
        err("export_job_not_found", 404)
    return {"id": task.id, "status": task.status, "error_code": task.error_code}


@router.get("/account/export-jobs/{tid}/download")
def download_export_job(tid: str, session: Session = Depends(db), user: User = Depends(current_user)):
    task = session.query(Task).filter_by(id=tid, owner_id=user.id, kind="account_export").first()
    if task is None or task.status != "succeeded":
        err("export_job_not_ready", 404)
    path = settings.storage_dir / "exports" / f"{task.id}.zip"
    if not path.is_file():
        err("export_file_missing", 404)
    return FileResponse(path, media_type="application/zip", filename="career-studio-export.zip")


@router.post("/account/delete-jobs")
def create_delete_job(payload: DeleteAccountIn, session: Session = Depends(db), user: User = Depends(current_user)):
    """异步注销：入队前校验密码/确认文字；返回后前端应退出登录。"""
    try:
        account_service.verify_delete_credentials(user, payload.password, payload.confirm)
    except ValueError as exc:
        err(str(exc), 400)
    task = Task(owner_id=user.id, kind="account_delete", payload={})
    session.add(task); session.commit(); session.refresh(task)
    return {"id": task.id, "kind": task.kind, "status": task.status}


@router.delete("/account")
def delete_account(payload: DeleteAccountIn, response: Response, session: Session = Depends(db), user: User = Depends(current_user)):
    """注销账号：校验密码与确认文字，删除全部业务数据/文件/会话/用户；失败整体回滚。"""
    try:
        account_service.delete_account(session, user, payload.password, payload.confirm)
    except ValueError as exc:
        err(str(exc), 400)
    response.delete_cookie(settings.auth_cookie_name, path="/")
    return {"status": "account_deleted"}
