"""投递服务：创建投递、状态机、事件历史。

投递固定引用岗位版本/简历版本/PDF（docs/02 §5.6、§4.19）：创建时校验这些
对象存在、归属正确、简历版本已确认、PDF 已生成且属于同一版本；后续主简历
再改也不会影响这条记录。状态变化只追加 application_events，不覆盖历史。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Application, ApplicationEvent, Document, JobVersion, ResumeVersion

# 正向流程允许跳级（如直接面试），但只能向后；拒绝/主动终止可从任意未终结状态进入。
STATUS_ORDER = ["pending", "applied", "screening", "assessment", "interview", "offer"]
TERMINAL_STATUSES = {"rejected", "withdrawn"}
ALL_STATUSES = set(STATUS_ORDER) | TERMINAL_STATUSES


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_event(event: ApplicationEvent) -> dict:
    return {
        "id": event.id,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "note": event.note,
        "created_at": event.created_at,
    }


def serialize_application(application: Application) -> dict:
    """API 输出：投递字段 + 追加式事件历史。"""
    return {
        "id": application.id,
        "job_id": application.job_id,
        "job_version_id": application.job_version_id,
        "resume_version_id": application.resume_version_id,
        "document_id": application.document_id,
        "status": application.status,
        "applied_at": application.applied_at,
        "channel": application.channel,
        "notes": application.notes,
        "created_at": application.created_at,
        "updated_at": application.updated_at,
        "events": [_serialize_event(event) for event in application.events],
    }


def create_application(
    db: Session,
    owner: str,
    job_version_id: str,
    resume_version_id: str,
    document_id: str | None = None,
    channel: str | None = None,
    notes: str | None = None,
    applied_at: datetime | None = None,
) -> Application:
    """创建一条“待投递”记录；PDF 可选，缺 PDF 时前端提示“待补材料”。"""
    job_version = db.query(JobVersion).filter_by(id=job_version_id, owner_id=owner).first()
    if job_version is None:
        raise ValueError("job_version_not_found")
    if job_version.job.deleted_at is not None:
        raise ValueError("job_deleted")
    if job_version.status != "confirmed":
        raise ValueError("job_version_not_confirmed")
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

    application = Application(
        owner_id=owner,
        job_id=job_version.job_id,
        job_version_id=job_version_id,
        resume_version_id=resume_version_id,
        document_id=document_id,
        status="pending",
        applied_at=applied_at,
        channel=channel,
        notes=notes,
    )
    application.events.append(ApplicationEvent(owner_id=owner, from_status=None, to_status="pending", note="创建投递"))
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


def _transition_allowed(current: str, target: str) -> bool:
    """状态机：正向可跳级但不可回退；拒绝/主动终止可从任意未终结状态进入。"""
    if current == target:
        return False
    if target in TERMINAL_STATUSES:
        return current not in TERMINAL_STATUSES
    if current in TERMINAL_STATUSES:
        return False
    return STATUS_ORDER.index(target) > STATUS_ORDER.index(current)


def update_status(db: Session, owner: str, application_id: str, target: str, note: str | None = None) -> Application:
    """更新当前状态并追加事件；非法目标/回退直接拒绝，不改历史。"""
    if target not in ALL_STATUSES:
        raise ValueError("invalid_application_status")
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    if not _transition_allowed(application.status, target):
        raise ValueError("invalid_status_transition")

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


def list_applications(db: Session, owner: str) -> list[Application]:
    return db.query(Application).filter_by(owner_id=owner).order_by(Application.created_at.desc()).all()
