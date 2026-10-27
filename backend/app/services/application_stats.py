"""V1.5 FUT-10：投递漏斗/渠道/阶段耗时只读聚合。

不新增表，不复制正文：只从 applications/application_events 读出状态与时间，
按 owner 隔离；小样本显式提示，避免把 2 条投递当成趋势。
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import mean

from sqlalchemy.orm import Session

from app.models import Application, Job, JobVersion, ResumeVersion

# 与 applications.STATUS_ORDER 一致；rejected/withdrawn 是终态，不进入正向漏斗。
FUNNEL = ("pending", "applied", "screening", "assessment", "interview", "offer")
TERMINAL = ("rejected", "withdrawn")


def _utc(value: datetime | None) -> datetime | None:
    """SQLite 可能返回 naive；“时间差”统一按 UTC 解释，避免负数耗时。"""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _duration_days(start: datetime | None, end: datetime | None) -> float | None:
    left, right = _utc(start), _utc(end)
    if left is None or right is None or right < left:
        return None
    return round((right - left).total_seconds() / 86400, 2)


def application_stats(db: Session, owner: str) -> dict:
    """返回样本量、漏斗、渠道、岗位分组与阶段平均耗时。"""
    rows = db.query(Application).filter_by(owner_id=owner).all()
    current = {status: 0 for status in FUNNEL + TERMINAL}
    reached = {status: 0 for status in FUNNEL}
    channels: dict[str, dict] = {}
    jobs: dict[str, dict] = {}
    job_versions: dict[str, dict] = {}
    resume_versions: dict[str, dict] = {}
    stage_durations: dict[str, list[float]] = {f"{a}->{b}": [] for a, b in zip(FUNNEL, FUNNEL[1:])}
    for application in rows:
        current[application.status] = current.get(application.status, 0) + 1
        channel = (application.channel or "").strip() or "未填写"
        bucket = channels.setdefault(channel, {"channel": channel, "total": 0, "in_progress": 0, "offer": 0, "rejected": 0})
        bucket["total"] += 1
        bucket["offer"] += int(application.status == "offer")
        bucket["rejected"] += int(application.status == "rejected")
        if application.status not in TERMINAL:
            bucket["in_progress"] += 1
        job = db.query(Job).filter_by(id=application.job_id, owner_id=owner).first()
        title = job.title if job else "未知岗位"
        job_bucket = jobs.setdefault(title, {"job": title, "total": 0, "offer": 0, "rejected": 0})
        job_bucket["total"] += 1
        job_bucket["offer"] += int(application.status == "offer")
        job_bucket["rejected"] += int(application.status == "rejected")

        jv = db.query(JobVersion).filter_by(id=application.job_version_id, owner_id=owner).first()
        jv_key = application.job_version_id
        jv_bucket = job_versions.setdefault(jv_key, {"job_version_id": jv_key, "job": title, "version": f"v{jv.number}" if jv else "", "total": 0, "in_progress": 0, "offer": 0, "rejected": 0})
        jv_bucket["total"] += 1
        jv_bucket["offer"] += int(application.status == "offer")
        jv_bucket["rejected"] += int(application.status == "rejected")
        if application.status not in TERMINAL:
            jv_bucket["in_progress"] += 1

        rv = db.query(ResumeVersion).filter_by(id=application.resume_version_id, owner_id=owner).first()
        rv_key = application.resume_version_id
        rv_bucket = resume_versions.setdefault(rv_key, {"resume_version_id": rv_key, "title": rv.title if rv else "", "version": f"v{rv.number}" if rv else "", "total": 0, "in_progress": 0, "offer": 0, "rejected": 0})
        rv_bucket["total"] += 1
        rv_bucket["offer"] += int(application.status == "offer")
        rv_bucket["rejected"] += int(application.status == "rejected")
        if application.status not in TERMINAL:
            rv_bucket["in_progress"] += 1

        events = sorted(application.events, key=lambda event: event.created_at)
        seen = set()
        for event in events:
            if event.to_status in FUNNEL:
                seen.add(event.to_status)
        for status in seen:
            reached[status] += 1
        # 阶段耗时按事件相邻时间差计算；同一阶段重复事件只取第一次进入后的下一段。
        for previous, following in zip(events, events[1:]):
            key = f"{previous.to_status}->{following.to_status}"
            value = _duration_days(previous.created_at, following.created_at)
            if key in stage_durations and value is not None:
                stage_durations[key].append(value)

    # 小样本阈值只提示，不阻止查看；少于 5 条不应被解读为趋势。
    sample_size = len(rows)
    return {
        "sample_size": sample_size,
        "small_sample": sample_size < 5,
        "current_counts": current,
        "reached_counts": reached,
        "channels": sorted(channels.values(), key=lambda item: (-item["total"], item["channel"])),
        "jobs": sorted(jobs.values(), key=lambda item: (-item["total"], item["job"])),
        "job_versions": sorted(job_versions.values(), key=lambda item: (-item["total"], item["job"], item["version"])),
        "resume_versions": sorted(resume_versions.values(), key=lambda item: (-item["total"], item["title"], item["version"])),
        "stage_durations": [
            {"stage": key, "average_days": round(mean(values), 2), "samples": len(values)}
            for key, values in stage_durations.items() if values
        ],
        "note": "仅统计当前账号的投递记录；小样本时不要解读为趋势或因果。",
    }
