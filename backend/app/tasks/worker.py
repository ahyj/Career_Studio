import time
from datetime import datetime, timedelta, timezone
from app.db.session import SessionLocal
from app.models import Task
from app.services.notifications import notify_terminal
from app.services.recycle import purge_all_expired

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
                    # 成功也要落终态：否则任务停在 running，租约过期后被反复领取、永远无法通知。
                    task.status = "succeeded"
                except Exception as error:
                    # 浏览器/存储等非业务异常也要落到 failed，否则任务会永远停在 running，
                    # 文档也停在 rendering；具体错误码保留可读原因，便于用户重试。
                    task.status = "failed"
                    task.error_code = str(error) if isinstance(error, ValueError) else "document_render_failed"
        elif task.kind == "account_delete":
            # 注销任务先保留自身：删除 owner 数据后仍要把任务置终态；owner 改成不可登录的占位值。
            from app.models import User
            from app.services.account import delete_account_queued
            user = session.get(User, task.owner_id)
            if user is None:
                task.status = "failed"; task.error_code = "account_not_found"
            else:
                try:
                    task.owner_id = f"deleted:{task.id}"
                    session.flush()
                    delete_account_queued(session, user, task.id)
                    task.status = "succeeded"; task.result = {"status": "deleted"}
                except Exception as error:
                    task.status = "failed"
                    task.error_code = str(error) if isinstance(error, ValueError) else "account_delete_failed"
        elif task.kind == "account_export":
            # 账号导出是长任务：生成 ZIP 后放独立 exports 目录，前端凭 task id 下载。
            from app.models import User
            from app.services.account import export_account_to_task
            user = session.get(User, task.owner_id)
            if user is None:
                task.status = "failed"; task.error_code = "account_not_found"
            else:
                try:
                    export_account_to_task(session, task)
                    task.result = {"filename": "career-studio-export.zip"}
                    task.status = "succeeded"
                except Exception as error:
                    task.status = "failed"
                    task.error_code = str(error) if isinstance(error, ValueError) else "account_export_failed"
        elif task.kind == "ocr":
            from app.models import File, FileText
            from app.services.ocr import ocr_file
            from app.services.storage import storage_path
            row = session.get(File, task.payload["file_id"])
            if row is None or row.deleted_at is not None:
                task.status = "failed"; task.error_code = "FILE_NOT_FOUND"
            else:
                try:
                    text, warnings, pages = ocr_file(storage_path(row.storage_key), row.filename)
                    session.add(FileText(file_id=row.id, owner_id=task.owner_id, text=text, kind="ocr", warnings=warnings, status="succeeded"))
                    task.status = "succeeded"; task.result = {"file_id": row.id, "pages": pages, "warnings": len(warnings)}
                except Exception as error:
                    # OCR 失败不阻塞手动创建；错误码固定，不把识别正文写进 task。
                    task.status = "failed"
                    task.error_code = str(error) if isinstance(error, ValueError) else "OCR_FAILED"
        else: task.status="failed"; task.error_code="UNREGISTERED_TASK"
        # claim 已把状态置为 running；终态变化才写通知，避免重复提醒。
        # 注销任务不写通知：账号已删除，通知收件人不复存在。
        if task.kind != "account_delete":
            notify_terminal(session, task, previous_status="running")
        session.commit(); return True

# 过期回收站清理不必每秒跑：60 秒一次足够，避免每个循环都扫三张表。
_PURGE_INTERVAL_SECONDS = 60
_last_purge = 0.0

def run_forever(interval=1):
    global _last_purge
    while True:
        now_mono = time.monotonic()
        if now_mono - _last_purge >= _PURGE_INTERVAL_SECONDS:
            _last_purge = now_mono
            with SessionLocal() as session:
                try:
                    purge_all_expired(session)
                except Exception:
                    # 清理是后台维护动作，失败不能带崩 Worker；下一轮再试。
                    session.rollback()
        run_once(); time.sleep(interval)

if __name__ == "__main__": run_forever()
