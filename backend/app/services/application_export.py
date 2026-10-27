"""V1.5 FUT-10：投递记录导出（CSV/XLSX）。

导出只包含投递元数据与版本标题，不包含简历正文、JD 正文、备注；
owner 校验与列表接口一致，避免把导出当成绕过权限的入口。
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Application, Job, JobVersion, Resume, ResumeVersion

HEADERS = ["投递ID", "岗位", "岗位版本", "简历", "简历版本", "状态", "渠道", "投递时间", "创建时间", "更新时间"]


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def export_rows(db: Session, owner: str) -> list[dict]:
    """按创建时间倒序读取当前账号的投递元数据；不读 notes。"""
    rows = db.query(Application).filter_by(owner_id=owner).order_by(Application.created_at.desc()).all()
    result = []
    for row in rows:
        jv = db.query(JobVersion).filter_by(id=row.job_version_id, owner_id=owner).first()
        job = db.query(Job).filter_by(id=row.job_id, owner_id=owner).first()
        rv = db.query(ResumeVersion).filter_by(id=row.resume_version_id, owner_id=owner).first()
        resume = db.query(Resume).filter_by(id=rv.resume_id, owner_id=owner).first() if rv else None
        result.append({
            "id": row.id,
            "job": job.title if job else "",
            "job_version": f"v{jv.number}" if jv else "",
            "resume": resume.title if resume else "",
            "resume_version": f"v{rv.number}" if rv else "",
            "status": row.status,
            "channel": row.channel or "",
            "applied_at": _iso(row.applied_at),
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
        })
    return result


def _values(row: dict) -> list[str]:
    return [row["id"], row["job"], row["job_version"], row["resume"], row["resume_version"], row["status"], row["channel"], row["applied_at"], row["created_at"], row["updated_at"]]


def to_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADERS)
    writer.writerows(_values(row) for row in rows)
    # Excel 打开 UTF-8 CSV 需要 BOM；不改变列内容。
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def to_xlsx(rows: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "投递记录"
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(_values(row))
    widths = [38, 24, 10, 24, 10, 14, 16, 26, 26, 26]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
