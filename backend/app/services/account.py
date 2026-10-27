"""账号数据导出与注销（FUT-07）。

导出：把当前 owner 的业务元数据 + 上传文件打成 ZIP，只用标准库 zipfile；
不导出 .env/密钥/内部存储路径，也不做加密。
注销：校验密码与确认文字后删除该 owner 的全部业务数据、上传文件、会话与账号；
任一步失败整体回滚，绝不半删。
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AIRun,
    AIRunStep,
    AIPreparation,
    AISuggestion,
    Application,
    ApplicationEvent,
    AuditEvent,
    Document,
    File,
    FileText,
    Job,
    JobRequirement,
    JobVersion,
    Match,
    MatchItem,
    Notification,
    Resume,
    ResumeItem,
    ResumeVersion,
    Task,
    User,
    UserSession,
    Workspace,
)
from app.core.config import settings
from app.services.applications import serialize_application
from app.services.auth import PASSWORD_HASH
from app.services.matching import serialize_match
from app.services.storage import storage_path

EXPORT_FILENAME = "career-studio-export.zip"
DELETE_CONFIRM_TEXT = "注销账号"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _resume_payload(row: Resume) -> dict:
    """简历含版本与条目；这是用户自己的数据，导出不做裁剪。"""
    return {
        "id": row.id,
        "title": row.title,
        "created_at": _iso(row.created_at),
        "deleted_at": _iso(row.deleted_at),
        "versions": [
            {
                "id": version.id,
                "number": version.number,
                "status": version.status,
                "kind": version.kind,
                "title": version.title,
                "revision": version.revision,
                "confirmed_at": _iso(version.confirmed_at),
                "created_at": _iso(version.created_at),
                "items": [
                    {"id": item.id, "item_type": item.item_type, "data": item.data, "position": item.position, "visible": item.visible}
                    for item in version.items
                ],
            }
            for version in row.versions
        ],
    }


def _job_payload(row: Job) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "created_at": _iso(row.created_at),
        "deleted_at": _iso(row.deleted_at),
        "versions": [
            {
                "id": version.id,
                "number": version.number,
                "status": version.status,
                "title": version.title,
                "jd_text": version.jd_text,
                "confirmed_at": _iso(version.confirmed_at),
                "created_at": _iso(version.created_at),
                "requirements": [
                    {"id": requirement.id, "category": requirement.category, "text": requirement.text, "weight": requirement.weight, "required": requirement.required, "source_quote": requirement.source_quote, "source": requirement.source, "position": requirement.position}
                    for requirement in version.requirements
                ],
            }
            for version in row.versions
        ],
    }


def _safe_zip_name(filename: str, file_id: str) -> str:
    """ZIP 条目只保留文件名本身，杜绝用户文件名里的路径穿越。"""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return f"files/{file_id}_{name}" if name else f"files/{file_id}"


def _audit(db: Session, *, owner_id: str | None, subject_id: str | None, action: str, target_id: str | None = None, meta: dict | None = None) -> None:
    """追加一条账号审计事件；只接收计数/格式摘要，调用方不得传正文或密钥。"""
    db.add(AuditEvent(owner_id=owner_id, subject_id=subject_id, action=action, status="succeeded", target_id=target_id, meta=meta or {}))


def export_account(db: Session, user: User) -> bytes:
    """生成 ZIP 字节流；JSON 里只有元数据，不含 storage_key/密码哈希等内部字段。"""
    owner = user.id
    files = db.query(File).filter_by(owner_id=owner).order_by(File.created_at).all()
    payload = {
        "account": {"id": user.id, "username": user.username, "role": user.role, "created_at": _iso(user.created_at)},
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "resumes": [_resume_payload(row) for row in db.query(Resume).filter_by(owner_id=owner).order_by(Resume.created_at).all()],
        "jobs": [_job_payload(row) for row in db.query(Job).filter_by(owner_id=owner).order_by(Job.created_at).all()],
        "matches": [serialize_match(db, row) for row in db.query(Match).filter_by(owner_id=owner).order_by(Match.created_at).all()],
        "applications": [serialize_application(row) for row in db.query(Application).filter_by(owner_id=owner).order_by(Application.created_at).all()],
        "documents": [
            {
                "id": row.id,
                "resume_version_id": row.resume_version_id,
                "template_version_id": row.template_version_id,
                "status": row.status,
                "page_count": row.page_count,
                "options": row.options,
                "created_at": _iso(row.created_at),
                "ready_at": _iso(row.ready_at),
            }
            for row in db.query(Document).filter_by(owner_id=owner).order_by(Document.created_at).all()
        ],
        # 文件只给可读元数据；storage_key 是内部路径，绝不导出。
        "files": [
            {"id": row.id, "filename": row.filename, "mime_type": row.mime_type, "size": row.size, "sha256": row.sha256, "created_at": _iso(row.created_at), "deleted_at": _iso(row.deleted_at)}
            for row in files
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("export.json", json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        for row in files:
            try:
                path = storage_path(row.storage_key)
            except ValueError:
                continue
            if path.is_file():
                archive.write(path, _safe_zip_name(row.filename, row.id))
    data = buffer.getvalue()
    # 导出成功才写事件；只记录格式与条数，不记录任何导出内容。
    _audit(db, owner_id=user.id, subject_id=user.id, action="account_export", target_id=user.id, meta={"format": "zip", "resumes": len(payload["resumes"]), "jobs": len(payload["jobs"]), "files": len(payload["files"])})
    db.commit()
    return data


def export_account_to_task(db: Session, task: Task) -> Path:
    """Worker 入口：生成导出 ZIP 到独立目录，返回路径；不把 ZIP 内容塞进任务结果。"""
    user = db.get(User, task.owner_id)
    if user is None:
        raise ValueError("account_not_found")
    data = export_account(db, user)
    export_dir = settings.storage_dir / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    target = export_dir / f"{task.id}.zip"
    target.write_bytes(data)
    return target


def _verify_password(user: User, password: str) -> None:
    """密码错误与账号不存在都返回同一错误码，避免被用来探测账号。"""
    try:
        ok = PASSWORD_HASH.verify(password, user.password_hash or "")
    except Exception:
        ok = False
    if not ok:
        raise ValueError("auth_invalid_credentials")


def _assert_cleared(db: Session, owner: str) -> None:
    """删除后复查：任何 owner 业务行残留都视为失败，触发整体回滚。"""
    scoped = (
        Workspace, File, FileText, Task, Resume, ResumeVersion, ResumeItem,
        Job, JobVersion, JobRequirement, Match, AIPreparation, AIRun,
        Document, Application, ApplicationEvent, Notification,
    )
    for model in scoped:
        if db.query(model).filter_by(owner_id=owner).count():
            raise ValueError("account_delete_failed")
    if db.query(User).filter_by(id=owner).count():
        raise ValueError("account_delete_failed")


def delete_account(db: Session, user: User, password: str, confirm: str) -> None:
    """注销账号：校验后按外键顺序删除全部业务数据、文件、会话与用户。

    为什么先校验再进事务：密码/确认文字错误不应产生任何写入。
    为什么删除顺序固定：applications 引用 documents/job/resume 版本，
    documents 引用 files，match_items/ai_run_steps/ai_suggestions 是子表；
    先子后父，SQLite 打开外键时也不会触发约束错误。
    """
    if confirm != DELETE_CONFIRM_TEXT:
        raise ValueError("account_delete_confirm_mismatch")
    _verify_password(user, password)
    owner = user.id
    storage_keys = [row.storage_key for row in db.query(File).filter_by(owner_id=owner).all()]
    try:
        db.query(ApplicationEvent).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Application).filter_by(owner_id=owner).delete(synchronize_session=False)
        run_ids = select(AIRun.id).where(AIRun.owner_id == owner)
        db.query(AISuggestion).filter(AISuggestion.run_id.in_(run_ids)).delete(synchronize_session=False)
        db.query(AIRunStep).filter(AIRunStep.run_id.in_(run_ids)).delete(synchronize_session=False)
        db.query(AIRun).filter_by(owner_id=owner).update({AIRun.retry_of_id: None}, synchronize_session=False)
        db.query(AIRun).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(AIPreparation).filter_by(owner_id=owner).delete(synchronize_session=False)
        match_ids = select(Match.id).where(Match.owner_id == owner)
        db.query(MatchItem).filter(MatchItem.match_id.in_(match_ids)).delete(synchronize_session=False)
        db.query(Match).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Document).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(FileText).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(File).filter_by(owner_id=owner).delete(synchronize_session=False)
        # 恢复生成的版本自引用；先断开，避免同一 DELETE 内触发外键。
        db.query(ResumeVersion).filter_by(owner_id=owner).update({ResumeVersion.restored_from_id: None}, synchronize_session=False)
        db.query(ResumeItem).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(ResumeVersion).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Resume).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(JobRequirement).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(JobVersion).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Job).filter_by(owner_id=owner).delete(synchronize_session=False)
        # 任务/运行重试链也是自引用，先断开再删。
        db.query(Task).filter_by(owner_id=owner).update({Task.retry_of_id: None}, synchronize_session=False)
        db.query(Task).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Notification).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(Workspace).filter_by(owner_id=owner).delete(synchronize_session=False)
        db.query(UserSession).filter_by(user_id=owner).delete(synchronize_session=False)
        db.query(User).filter_by(id=owner).delete(synchronize_session=False)
        # 审计：先把该账号历史事件的 owner 关联置空（保留 subject_id），再追加注销事件。
        # 事件与删除同一事务提交：失败整体回滚，不会留下“已记成功但没删掉”的假事件。
        db.query(AuditEvent).filter_by(owner_id=owner).update({AuditEvent.owner_id: None}, synchronize_session=False)
        _audit(db, owner_id=None, subject_id=owner, action="account_delete", target_id=owner, meta={"files": len(storage_keys)})
        _assert_cleared(db, owner)
        db.commit()
    except Exception:
        # 任一步失败整体回滚；对外只暴露固定错误码，不把数据库细节带给客户端。
        db.rollback()
        raise ValueError("account_delete_failed")
    # 数据库已提交后清理磁盘；失败最多留下无主文件，不回滚已完成的注销。
    for key in storage_keys:
        try:
            path = storage_path(key)
            if path.is_file():
                path.unlink()
        except (ValueError, OSError):
            pass
