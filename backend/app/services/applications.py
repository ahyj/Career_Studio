"""投递服务：创建投递、状态机、事件历史。

两条创建路径（docs/02 §5.6、2026-11-04 用户要求）：
- 旧路径：传 job_version_id 时固定引用岗位版本/简历版本/PDF，校验这些对象存在、
  归属正确、简历版本已确认、PDF 已生成且属于同一版本；后续主简历再改也不影响记录。
- 独立记录：不传 job_version_id 时不再要求岗位/简历，只要求 source 或 company 至少
  一个，其余字段按记录内容清洗后落库；JD 文字/图片按 jd_mode 二选一。
状态变化只追加 application_events，不覆盖历史；状态机与事件逻辑两条路径共用。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Application, ApplicationEvent, Document, File, JobVersion, ResumeVersion

# 2026-11-04 用户要求投递情况可自由修改，不再限制状态机顺序。
# 新选项：已投递 / 一面 / 二面 / 三面 / 笔试 / Offer 已同意 / Offer 已拒绝。
STATUS_ORDER = ["applied", "interview_1", "interview_2", "interview_3", "assessment", "offer_accepted", "offer_declined"]
# 旧记录状态仍可序列化/更新；新 UI 只给新选项。
LEGACY_STATUSES = {"pending", "screening", "interview", "offer", "rejected", "withdrawn"}
ALL_STATUSES = set(STATUS_ORDER) | LEGACY_STATUSES

# 字段上限：与 schemas.application 的 max_length 对齐，Pydantic 已拦一遍，服务层再
# 兜一次是为了防止内部调用（脚本/导入）绕过校验写进超长正文。
MAX_SOURCE = 120
MAX_COMPANY = 200
MAX_CHANNEL = 120
MAX_JD_TEXT = 200_000
MAX_JD_IMAGE = 1_200_000
MAX_GREETING = 4_000
MAX_INTRO = 8_000

# JD 图片只接受浏览器压缩后的 data URL（与 services.matching.JD_IMAGE_PREFIXES 同源）。
# 投递不依赖匹配服务，这里保留一份常量，避免为了三行字符串引入跨模块耦合。
JD_IMAGE_PREFIXES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: str | None, limit: int) -> str:
    """去首尾空白并按上限截断；None 与纯空白都归成空串。"""
    return (value or "").strip()[:limit]


def _clean_optional(value: str | None, limit: int) -> str | None:
    """可空文本列统一把空串落成 NULL，避免“NULL 与空串”两种未填写表示。"""
    return _clean(value, limit) or None


def _clean_jd(mode: str, jd_text: str | None, jd_image: str | None) -> tuple[str, str, str]:
    """JD 文字/图片二选一，返回 (mode, text, image)。

    图片模式带合法图片时只留图片；图片前缀非法直接报错，避免把普通 URL 当图片存；
    图片模式却没有图片时退回文字模式，不静默丢掉用户已经写好的 JD。
    """
    text = _clean(jd_text, MAX_JD_TEXT)
    image = _clean(jd_image, MAX_JD_IMAGE)
    if mode == "image" and image:
        if not image.startswith(JD_IMAGE_PREFIXES):
            raise ValueError("invalid_jd_image")
        return "image", "", image
    return "text", text, ""


def _resolve_resume_file(db: Session, owner: str, resume_file_id: str) -> File:
    """简历附件必须是当前 owner 名下、未删除的 PDF；软删除文件不能继续被引用。"""
    row = db.query(File).filter_by(id=resume_file_id, owner_id=owner).filter(File.deleted_at.is_(None)).first()
    if row is None:
        raise ValueError("resume_file_not_found")
    if not row.filename.lower().endswith(".pdf"):
        raise ValueError("resume_file_not_pdf")
    return row


def _serialize_event(event: ApplicationEvent) -> dict:
    return {
        "id": event.id,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "note": event.note,
        "created_at": event.created_at,
    }


def serialize_application(application: Application) -> dict:
    """API 输出：记录内容字段 + 旧岗位/简历引用（可空）+ 追加式事件历史。"""
    return {
        "id": application.id,
        "source": application.source,
        "company": application.company,
        "jd_mode": application.jd_mode or "text",
        "jd_text": application.jd_text or "",
        "jd_image": application.jd_image or "",
        "resume_file_id": application.resume_file_id,
        "greeting": application.greeting or "",
        "intro": application.intro or "",
        "status": application.status,
        "applied_at": application.applied_at,
        "channel": application.channel,
        "notes": application.notes,
        "job_id": application.job_id,
        "job_version_id": application.job_version_id,
        "resume_version_id": application.resume_version_id,
        "document_id": application.document_id,
        "created_at": application.created_at,
        "updated_at": application.updated_at,
        "events": [_serialize_event(event) for event in application.events],
    }


def create_application(
    db: Session,
    owner: str,
    job_version_id: str | None = None,
    resume_version_id: str | None = None,
    document_id: str | None = None,
    channel: str | None = None,
    notes: str | None = None,
    applied_at: datetime | None = None,
    *,
    source: str | None = None,
    company: str | None = None,
    jd_mode: str = "text",
    jd_text: str = "",
    jd_image: str = "",
    resume_file_id: str | None = None,
    greeting: str = "",
    intro: str = "",
    status: str = "pending",
) -> Application:
    """创建一条投递记录；status 表示创建时的投递情况（默认待投递）。

    旧路径（传 job_version_id）沿用 Step 6 的全部校验；独立记录只校验 source/company、
    JD 与简历附件。两种路径都写一条 from_status=None 的初始事件，保证历史从第一刻完整。
    """
    if status not in ALL_STATUSES:
        raise ValueError("invalid_application_status")

    job_id: str | None = None
    if job_version_id:
        # —— 旧路径：固定引用岗位版本 + 确认简历 + PDF ——
        job_version = db.query(JobVersion).filter_by(id=job_version_id, owner_id=owner).first()
        if job_version is None:
            raise ValueError("job_version_not_found")
        if job_version.job.deleted_at is not None:
            raise ValueError("job_deleted")
        if job_version.status != "confirmed":
            raise ValueError("job_version_not_confirmed")
        if not resume_version_id:
            raise ValueError("version_not_found")
        resume_version = db.query(ResumeVersion).filter_by(id=resume_version_id, owner_id=owner).first()
        if resume_version is None:
            raise ValueError("version_not_found")
        if resume_version.resume.deleted_at is not None:
            raise ValueError("resume_deleted")
        if resume_version.status != "confirmed":
            raise ValueError("confirmed_version_required")

        if document_id:
            document = db.query(Document).filter_by(id=document_id, owner_id=owner).first()
            if document is None:
                raise ValueError("document_not_found")
            if document.status != "ready":
                raise ValueError("document_not_ready")
            if document.resume_version_id != resume_version_id:
                raise ValueError("document_version_mismatch")
        job_id = job_version.job_id
    else:
        # —— 独立记录：不引用岗位/简历/PDF，避免留下悬空外键 ——
        resume_version_id = None
        document_id = None
        if not (_clean(source, MAX_SOURCE) or _clean(company, MAX_COMPANY)):
            raise ValueError("source_or_company_required")

    resume_row = _resolve_resume_file(db, owner, resume_file_id) if resume_file_id else None
    mode, text, image = _clean_jd(jd_mode, jd_text, jd_image)

    application = Application(
        owner_id=owner,
        job_id=job_id,
        job_version_id=job_version_id or None,
        resume_version_id=resume_version_id,
        document_id=document_id,
        source=_clean_optional(source, MAX_SOURCE),
        company=_clean_optional(company, MAX_COMPANY),
        jd_mode=mode,
        jd_text=text,
        jd_image=image,
        resume_file_id=resume_row.id if resume_row else None,
        greeting=_clean(greeting, MAX_GREETING),
        intro=_clean(intro, MAX_INTRO),
        status=status,
        # 直接建成“已投递”时补投递时间，与状态机里 applied 的补时逻辑保持一致。
        applied_at=applied_at or (_now() if status == "applied" else None),
        channel=_clean_optional(channel, MAX_CHANNEL),
        notes=_clean(notes, 2000) or None,
    )
    application.events.append(ApplicationEvent(owner_id=owner, from_status=None, to_status=status, note="创建投递"))
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


def update_status(db: Session, owner: str, application_id: str, target: str, note: str | None = None) -> Application:
    """自由更新投递情况并追加一条事件；不再限制前进/回退顺序。"""
    if target not in ALL_STATUSES:
        raise ValueError("invalid_application_status")
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    if application.status == target:
        return application

    application.events.append(
        ApplicationEvent(owner_id=owner, from_status=application.status, to_status=target, note=note)
    )
    application.status = target
    application.updated_at = _now()
    if target == "applied" and application.applied_at is None:
        application.applied_at = application.updated_at
    db.commit()
    db.refresh(application)
    return application


def get_application(db: Session, owner: str, application_id: str) -> Application | None:
    return db.query(Application).filter_by(id=application_id, owner_id=owner).first()


def update_notes(db: Session, owner: str, application_id: str, notes: str | None) -> Application:
    """编辑投递备注（可选字段）；空串落成 NULL，避免空串与未填写两种语义。"""
    application = get_application(db, owner, application_id)
    if application is None:
        raise ValueError("application_not_found")
    application.notes = _clean(notes, 2000) or None
    application.updated_at = _now()
    db.commit()
    db.refresh(application)
    return application


def list_applications(db: Session, owner: str) -> list[Application]:
    return db.query(Application).filter_by(owner_id=owner).order_by(Application.created_at.desc()).all()
