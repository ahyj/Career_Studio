"""FUT-05 站内通知：任务终态写摘要、列表/已读、owner 隔离。"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import Notification, Task
from app.services.notifications import create_notification

client = TestClient(app)


def _clear_queue() -> None:
    """清掉其它用例遗留的队列任务，保证 run_once 领取的就是本用例创建的任务。

    running 也一并取消：claim() 会把租约过期的 running 重新入队，全套件运行超过
    30s 租约后，早先用例留下的 running 任务会插到本用例任务前面，断言就会落到
    别的通知上。测试里没有并发 Worker，取消 running 不影响真实执行。
    """
    with SessionLocal() as session:
        session.query(Task).filter(Task.status.in_(["queued", "running"])).update(
            {"status": "cancelled", "lease_until": None}, synchronize_session=False
        )
        session.commit()


def _notification_count() -> int:
    with SessionLocal() as session:
        return session.query(Notification).count()


def test_task_success_writes_summary_without_content():
    """场景：排队任务被 Worker 执行成功；预期产生 task_succeeded 通知，且不含文件正文。"""
    _clear_queue()
    upload = client.post(
        "/api/files",
        headers={"x-filename": "notice.md"},
        content="机密正文：不应出现在通知里".encode("utf-8"),
    )
    assert upload.status_code == 200, upload.text
    with SessionLocal() as session:
        session.add(Task(owner_id="local-owner", kind="extract_file", payload={"file_id": upload.json()["id"]}))
        session.commit()

    from app.tasks.worker import run_once

    assert run_once() is True
    rows = client.get("/api/notifications").json()
    row = next(item for item in rows if item["kind"] == "task_succeeded" and "extract_file" in (item["body"] or ""))
    assert row["title"]
    assert "extract_file" in row["body"]
    assert "机密正文" not in row["body"] and "机密正文" not in row["title"]

    # 队列已空时再跑一轮不能重复写通知（只对实际状态变化写一次）。
    before = _notification_count()
    assert run_once() is False
    assert _notification_count() == before


def test_task_failure_and_cancel_write_notifications():
    """场景：未知任务失败、排队任务被用户取消；预期分别产生 task_failed/task_cancelled。"""
    _clear_queue()
    with SessionLocal() as session:
        task = Task(owner_id="local-owner", kind="unknown_kind")
        session.add(task)
        session.commit()
        session.refresh(task)
    from app.tasks.worker import run_once

    assert run_once() is True
    rows = client.get("/api/notifications").json()
    assert any(
        item["kind"] == "task_failed" and "error_code=UNREGISTERED_TASK" in (item["body"] or "")
        for item in rows
    )

    _clear_queue()
    with SessionLocal() as session:
        task = Task(owner_id="local-owner", kind="extract_file", payload={"file_id": "not-exist"})
        session.add(task)
        session.commit()
        session.refresh(task)
        task_id = task.id
    cancelled = client.post(f"/api/tasks/{task_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    rows = client.get("/api/notifications").json()
    assert any(item["kind"] == "task_cancelled" and "task_kind=extract_file" in (item["body"] or "") for item in rows)


def test_mark_read_and_read_all():
    """场景：单条已读与全部已读；预期 read_at 被写入，列表返回最新状态。"""
    with SessionLocal() as session:
        row = create_notification(session, "local-owner", "task_succeeded", "测试通知", "task_kind=extract_file")
        session.commit()
        notification_id = row.id

    assert client.post(f"/api/notifications/{notification_id}/read").status_code == 200
    listed = {item["id"]: item for item in client.get("/api/notifications").json()}
    assert listed[notification_id]["read_at"] is not None

    assert client.post("/api/notifications/read-all").status_code == 200
    assert all(item["read_at"] is not None for item in client.get("/api/notifications").json())


def test_notification_cross_owner_is_404():
    """场景：读取其他 owner 的通知；预期 404，且列表不返回该条。"""
    with SessionLocal() as session:
        row = create_notification(session, "other-owner", "task_failed", "别人的通知", "task_kind=x")
        session.commit()
        notification_id = row.id

    assert client.post(f"/api/notifications/{notification_id}/read").status_code == 404
    assert all(item["id"] != notification_id for item in client.get("/api/notifications").json())
