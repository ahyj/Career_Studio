"""回收站：简历/岗位/文件的软删除、恢复与彻底清理（FUT-06）。

保留 7 天：软删除只写 deleted_at，所有列表/计数/可用性检查都要过滤；
过期由 Worker 定期调用 purge_expired 清理。彻底删除要处理外键与磁盘文件，
被 applications/documents 引用时拒绝（object_in_use），避免历史记录悬空。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import Application, Document, File, FileText, Job, Match, Resume, ResumeVersion
from app.services.storage import storage_path

RETENTION_DAYS = 7
# kind 是 API 对外名词，避免把内部表名暴露给前端。
_MODELS = {"resume": Resume, "job": Job, "file": File}
_TITLES = {"resume": "title", "job": "title", "file": "filename"}


def _utc(value: datetime) -> datetime:
    """SQLite 读出的时间可能是 naive，项目时间统一按 UTC 解释。"""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expires_at(deleted_at: datetime) -> datetime:
    return _utc(deleted_at) + timedelta(days=RETENTION_DAYS)


def _serialize(kind: str, row) -> dict:
    deleted_at = _utc(row.deleted_at)
    return {
        "kind": kind,
        "id": row.id,
        "title": getattr(row, _TITLES[kind]),
        "deleted_at": deleted_at,
        "expires_at": _expires_at(deleted_at),
    }


def soft_delete(db: Session, owner: str, kind: str, object_id: str) -> dict:
    """把对象移入回收站；已删除或不属于当前 owner 一律 404（不泄露存在性）。"""
    model = _MODELS.get(kind)
    if model is None:
        raise ValueError("not_found")
    row = db.query(model).filter_by(id=object_id, owner_id=owner).filter(model.deleted_at.is_(None)).first()
    if row is None:
        raise ValueError("not_found")
    row.deleted_at = _now()
    db.commit()
    db.refresh(row)
    return _serialize(kind, row)


def list_items(db: Session, owner: str) -> list[dict]:
    """三类已删除对象合并后按删除时间倒序；只返回标题，不返回正文。"""
    rows = []
    for kind, model in _MODELS.items():
        for row in db.query(model).filter(model.owner_id == owner, model.deleted_at.is_not(None)).all():
            rows.append(_serialize(kind, row))
    rows.sort(key=lambda item: item["deleted_at"], reverse=True)
    return rows


def _restore_conflict(db: Session, kind: str, row) -> bool:
    """恢复前检查同 owner 的唯一键冲突（文件存储键）。

    岗位版本号/简历版本号在软删除期间不会产生同键新行，所以这里只防御文件键；
    真出现冲突时返回 400，让用户先处理占用方，而不是覆盖数据。
    """
    if kind == "file":
        return db.query(File).filter(
            File.storage_key == row.storage_key,
            File.id != row.id,
            File.deleted_at.is_(None),
        ).first() is not None
    return False


def restore(db: Session, owner: str, kind: str, object_id: str) -> dict:
    """清空 deleted_at 恢复对象；对象不在回收站时 404。"""
    model = _MODELS.get(kind)
    if model is None:
        raise ValueError("not_found")
    row = db.query(model).filter_by(id=object_id, owner_id=owner).filter(model.deleted_at.is_not(None)).first()
    if row is None:
        raise ValueError("not_found")
    if _restore_conflict(db, kind, row):
        raise ValueError("restore_conflict")
    row.deleted_at = None
    db.commit()
    return {"kind": kind, "id": row.id, "deleted_at": None}


def _purge_resume(db: Session, owner: str, row: Resume) -> None:
    version_ids = [version.id for version in row.versions]
    if version_ids:
        # 投递/文档固定引用简历版本；被引用时不能硬删，否则历史记录失去依据。
        in_use = db.query(Application).filter(
            Application.owner_id == owner, Application.resume_version_id.in_(version_ids)
        ).first() or db.query(Document).filter(
            Document.owner_id == owner, Document.resume_version_id.in_(version_ids)
        ).first()
        if in_use:
            raise ValueError("object_in_use")
        # 匹配报告是派生数据：没有投递/文档引用时随简历一起清理（含逐条结果）。
        for match in db.query(Match).filter(
            Match.owner_id == owner, Match.resume_version_id.in_(version_ids)
        ).all():
            db.delete(match)
        # 恢复生成的版本会自引用 restored_from_id；先断开，避免删除顺序触发外键。
        db.query(ResumeVersion).filter(ResumeVersion.id.in_(version_ids)).update(
            {ResumeVersion.restored_from_id: None}, synchronize_session=False
        )
    db.delete(row)
    db.commit()


def _purge_job(db: Session, owner: str, row: Job) -> None:
    version_ids = [version.id for version in row.versions]
    if version_ids:
        in_use = db.query(Application).filter(
            Application.owner_id == owner,
            or_(Application.job_id == row.id, Application.job_version_id.in_(version_ids)),
        ).first()
        if in_use:
            raise ValueError("object_in_use")
        for match in db.query(Match).filter(
            Match.owner_id == owner, Match.job_version_id.in_(version_ids)
        ).all():
            db.delete(match)
    db.delete(row)
    db.commit()


def _purge_file(db: Session, owner: str, row: File) -> None:
    # 文档固定引用生成的文件；被引用时拒绝，避免下载链接指向已删除文件。
    if db.query(Document).filter(Document.owner_id == owner, Document.file_id == row.id).first():
        raise ValueError("object_in_use")
    # 投递附件（0022 起 applications.resume_file_id）同样固定引用这个文件：
    # 被引用时拒绝硬删，否则外键会直接报错，投递记录也会留下失效的下载链接。
    if db.query(Application).filter(Application.owner_id == owner, Application.resume_file_id == row.id).first():
        raise ValueError("object_in_use")
    db.query(FileText).filter(FileText.file_id == row.id).delete(synchronize_session=False)
    key = row.storage_key
    db.delete(row)
    db.commit()
    # 磁盘清理放在提交之后：数据库行已删除，最多留下无主文件，不能反向回滚已成功的删除。
    try:
        path = storage_path(key)
        if path.is_file():
            path.unlink()
    except (ValueError, OSError):
        # 旧数据键非法或文件已被手动清理时忽略；storage_path 已挡住路径穿越。
        pass


def _purge_row(db: Session, owner: str, kind: str, row) -> None:
    {"resume": _purge_resume, "job": _purge_job, "file": _purge_file}[kind](db, owner, row)


def purge(db: Session, owner: str, kind: str, object_id: str) -> dict:
    """彻底删除回收站对象；被投递/文档引用时抛 object_in_use（路由转 400）。"""
    model = _MODELS.get(kind)
    if model is None:
        raise ValueError("not_found")
    row = db.query(model).filter_by(id=object_id, owner_id=owner).filter(model.deleted_at.is_not(None)).first()
    if row is None:
        raise ValueError("not_found")
    _purge_row(db, owner, kind, row)
    return {"kind": kind, "id": object_id, "purged": True}


def purge_expired(db: Session, owner: str, now: datetime | None = None) -> int:
    """清理超过保留期的回收站对象；被引用的对象保留，等引用解除后再清。

    now 可注入固定时间，测试无需等待 7 天。
    """
    cutoff = _utc(now or _now()) - timedelta(days=RETENTION_DAYS)
    total = 0
    for kind, model in _MODELS.items():
        rows = db.query(model).filter(
            model.owner_id == owner,
            model.deleted_at.is_not(None),
            model.deleted_at < cutoff,
        ).all()
        for row in rows:
            try:
                _purge_row(db, owner, kind, row)
                total += 1
            except ValueError:
                # object_in_use：保留在回收站，下轮再试；不能为了清理破坏投递/文档。
                db.rollback()
    return total


def purge_all_expired(db: Session, now: datetime | None = None) -> int:
    """Worker 入口：遍历所有存在过期回收站对象的 owner，逐个清理。"""
    cutoff = _utc(now or _now()) - timedelta(days=RETENTION_DAYS)
    owners: set[str] = set()
    for model in _MODELS.values():
        owners.update(
            owner_id for (owner_id,) in db.query(model.owner_id).filter(
                model.deleted_at.is_not(None), model.deleted_at < cutoff
            ).distinct().all()
        )
    return sum(purge_expired(db, owner, now) for owner in owners)
