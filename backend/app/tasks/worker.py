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
        else: task.status="failed"; task.error_code="UNREGISTERED_TASK"
        session.commit(); return True

def run_forever(interval=1):
    while True:
        run_once(); time.sleep(interval)

if __name__ == "__main__": run_forever()
