"""V1.5 FUT-15：管理员元数据/账号状态/重置密码/审计只读。

边界：管理员只能看元数据与审计摘要，不能读简历/JD/匹配正文；
不能停用/重置自己；重置密码返回一次性临时密码，不写日志。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import AuditEvent, User, UserSession
from app.services.auth import PASSWORD_HASH


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "disabled": user.disabled,
        "must_change_password": user.must_change_password,
        "created_at": user.created_at,
    }


def list_users(db: Session) -> list[dict]:
    return [_serialize_user(row) for row in db.query(User).order_by(User.created_at).all()]


def set_user_disabled(db: Session, actor: User, user_id: str, disabled: bool) -> dict:
    if user_id == actor.id:
        raise ValueError("cannot_modify_self")
    target = db.get(User, user_id)
    if target is None:
        raise ValueError("user_not_found")
    target.disabled = disabled
    if disabled:
        db.query(UserSession).filter_by(user_id=target.id, revoked_at=None).update(
            {"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False
        )
    db.commit(); db.refresh(target)
    return _serialize_user(target)


def reset_password(db: Session, actor: User, user_id: str) -> dict:
    if user_id == actor.id:
        raise ValueError("cannot_modify_self")
    target = db.get(User, user_id)
    if target is None:
        raise ValueError("user_not_found")
    temporary = secrets.token_urlsafe(12)
    target.password_hash = PASSWORD_HASH.hash(temporary)
    target.must_change_password = True
    db.query(UserSession).filter_by(user_id=target.id, revoked_at=None).update(
        {"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False
    )
    db.commit()
    # 临时密码只在这里返回一次；不落审计/日志。
    return {"id": target.id, "temporary_password": temporary, "must_change_password": True}


def list_audit_events(db: Session, limit: int = 100) -> list[dict]:
    rows = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(min(200, max(1, limit))).all()
    return [
        {
            "id": row.id,
            "subject_id": row.subject_id,
            "action": row.action,
            "status": row.status,
            "target_id": row.target_id,
            "meta": row.meta,
            "created_at": row.created_at,
        }
        for row in rows
    ]


def backups_status() -> dict:
    """当前没有自动备份服务；明确返回未配置，不假装有备份。"""
    return {"configured": False, "note": "V1.1/V1.5 未接入自动备份；请按 docs/09 手动备份数据库与 storage。"}
