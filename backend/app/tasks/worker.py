import time
from datetime import datetime, timedelta, timezone
from app.db.session import SessionLocal
from app.models import Task

def claim(session):
    now=datetime.now(timezone.utc)
    session.query(Task).filter(Task.status=="running", Task.lease_until < now).update({"status":"queued","lease_until":None})
    task=session.query(Task).filter_by(status="queued").order_by(Task.created_at).first()
    if not task: return None
    task.status="running"; task.attempt += 1; task.lease_until=now+timedelta(seconds=30); session.commit(); return task

def run_once(client=None):
    with SessionLocal() as session:
        task=claim(session)
        if task is None: return False
        if task.cancel_requested: task.status="cancelled"
        elif task.kind == "ai_run":
            from app.services.ai import run_ai
            run_ai(session, task.owner_id, task.payload["run_id"], client=client)
        elif task.kind == "extract_file":
            from app.api.routes import extract_file
            row=session.get(__import__("app.models", fromlist=["File"]).File, task.payload["file_id"])
            if row: extract_file(session, row, task)
            else: task.status="failed"; task.error_code="FILE_NOT_FOUND"
        elif task.kind == "document_render":
            # 渲染失败必须让 task 进入 failed，不能吞异常，否则文档会永远停在 rendering。
            from app.models import Document
            from app.services.render import render_document
            document = session.get(Document, task.payload["document_id"])
            if document is None:
                task.status = "failed"; task.error_code = "document_not_found"
            else:
                try:
                    render_document(session, document)
                except Exception as error:
                    # 浏览器/存储等非业务异常也要落到 failed，否则任务会永远停在 running，
                    # 文档也停在 rendering；具体错误码保留可读原因，便于用户重试。
                    task.status = "failed"
                    task.error_code = str(error) if isinstance(error, ValueError) else "document_render_failed"
        else: task.status="failed"; task.error_code="UNREGISTERED_TASK"
        session.commit(); return True

def run_forever(interval=1):
    while True:
        run_once(); time.sleep(interval)

if __name__ == "__main__": run_forever()
