"""通知服务：任务完成/失败/取消写一条摘要，按 owner 隔离。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Notification
from app.models.entities import now


def create_notification(db: Session, owner: str, kind: str, title: str, body: str | None = None) -> Notification:
    row = Notification(owner_id=owner, kind=kind, title=title[:200], body=body)
    db.add(row)
    db.flush()
    return row


# 任务终态 → 通知类型/短标题；标题不拼业务内容，body 只放任务类型与错误码。
_TERMINAL_TITLES = {"succeeded": "任务完成", "failed": "任务失败", "cancelled": "任务已取消"}


def notify_terminal(db: Session, task, previous_status: str | None = None) -> Notification | None:
    """任务首次进入 succeeded/failed/cancelled 时写一条摘要通知。

    为什么要 previous_status：同一任务可能被重复提交/清理，只有状态真的变化才通知，
    避免重试或重复调用产生多条重复提醒。body 只放 task kind 与 error_code，
    绝不写入 payload/简历/JD 正文。
    """
    if task.status not in _TERMINAL_TITLES or task.status == previous_status:
        return None
    body = f"task_kind={task.kind}"
    if task.error_code:
        body += f";error_code={task.error_code}"
    return create_notification(db, task.owner_id, f"task_{task.status}", _TERMINAL_TITLES[task.status], body)


def list_notifications(db: Session, owner: str, limit: int = 50) -> list[Notification]:
    return db.query(Notification).filter_by(owner_id=owner).order_by(Notification.created_at.desc()).limit(limit).all()


def mark_read(db: Session, owner: str, notification_id: str) -> Notification | None:
    row = db.query(Notification).filter_by(id=notification_id, owner_id=owner).first()
    if row and row.read_at is None:
        row.read_at = now()
        db.commit()
    return row


def mark_all_read(db: Session, owner: str) -> int:
    count = db.query(Notification).filter_by(owner_id=owner, read_at=None).update({"read_at": now()}, synchronize_session=False)
    db.commit()
    return count
