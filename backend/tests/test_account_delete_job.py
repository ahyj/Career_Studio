"""异步注销：入队校验复用、Worker 删除后保留任务/审计。"""
from app.db.session import SessionLocal
from app.models import AuditEvent, Resume, Task, User
from app.services.account import delete_account_queued
from app.services.auth import register


def test_queued_delete_removes_data_but_keeps_task_and_audit():
    with SessionLocal() as session:
        user = register(session, "delete-job-user", "password123")
        session.add(Resume(owner_id=user.id, title="待注销"))
        task = Task(owner_id=user.id, kind="account_delete", payload={})
        session.add(task)
        session.commit()
        uid, tid = user.id, task.id
        # Worker 先把任务 owner 改成占位值，再执行删除；任务本身不能被级联删掉。
        task.owner_id = f"deleted:{task.id}"
        session.flush()
        delete_account_queued(session, user, task.id)
        # 模拟 Worker 落终态，避免这条占位 owner 的任务留在下一用例的队列里。
        task.status = "succeeded"
        session.commit()
    with SessionLocal() as session:
        assert session.get(User, uid) is None
        assert session.query(Resume).filter_by(owner_id=uid).count() == 0
        kept = session.get(Task, tid)
        assert kept is not None and kept.owner_id == f"deleted:{tid}"
        events = session.query(AuditEvent).filter_by(subject_id=uid, action="account_delete").all()
        assert len(events) == 1 and events[0].owner_id is None
