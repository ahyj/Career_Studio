"""V1.5 FUT-14：批量导入 JD / 批量匹配（同步、逐条结果，最多 10 条）。

为什么不把批量塞进一个事务：一条 JD 非法不应回滚其他成功项；逐条返回
job_id/version_id/error，前端能定位并重试。任务化留给数据量更大的版本。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Job, JobVersion
from app.services.matching import create_match
from app.services.resumes import active_resume_version

MAX_BATCH = 10


def create_jobs_batch(db: Session, owner: str, items: list[dict]) -> dict:
    """批量创建岗位草稿；逐条校验/提交，返回成功与失败明细。"""
    if not 1 <= len(items) <= MAX_BATCH:
        raise ValueError("batch_invalid_size")
    created, failed = [], []
    for index, item in enumerate(items):
        title = str(item.get("title") or "").strip()
        jd_text = str(item.get("jd_text") or "").strip()
        if not title or not jd_text:
            failed.append({"index": index, "error": "invalid_job"})
            continue
        if len(title) > 200:
            failed.append({"index": index, "error": "title_too_long"})
            continue
        job = Job(owner_id=owner, title=title[:200])
        version = JobVersion(owner_id=owner, number=1, title=title[:200], jd_text=jd_text)
        job.versions = [version]
        db.add(job)
        db.commit()
        db.refresh(version)
        created.append({"index": index, "job_id": job.id, "version_id": version.id, "title": job.title})
    return {"created": created, "failed": failed, "count": len(created)}


def match_batch(db: Session, owner: str, resume_version_id: str, job_version_ids: list[str]) -> dict:
    """用同一 confirmed 简历版本批量匹配；每份岗位独立校验，失败不拖累其他。"""
    clean = [item.strip() for item in job_version_ids if item and item.strip()]
    if not 1 <= len(clean) <= MAX_BATCH:
        raise ValueError("batch_invalid_size")
    # 先统一校验简历归属/confirmed，避免逐条重复报同一个错误。
    active_resume_version(db, owner, resume_version_id)
    from app.models import ResumeVersion
    resume_version = db.query(ResumeVersion).filter_by(id=resume_version_id, owner_id=owner).first()
    if resume_version is None or resume_version.status != "confirmed":
        raise ValueError("confirmed_version_required")
    results, failed = [], []
    for index, job_version_id in enumerate(clean):
        try:
            match = create_match(db, owner, resume_version_id, job_version_id)
            results.append({"index": index, "job_version_id": job_version_id, "match_id": match.id})
        except ValueError as exc:
            failed.append({"index": index, "job_version_id": job_version_id, "error": str(exc)})
    return {"matches": results, "failed": failed, "count": len(results)}
