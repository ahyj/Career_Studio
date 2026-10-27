"""AI 对比摘要（可选 A3）：把 2–3 份已算好的报告交给 Dify 做只读摘要。

不重新打分、不改匹配报告；输出严格 JSON，失败由上层 fail-closed。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.dify import configured_client
from app.models import Job, JobVersion
from app.schemas.compare_summary import CompareSummary
from app.services.compare import compare_matches

INSTRUCTION = "只基于输入的现有指标与条目做对比摘要；不得重算/修改分数或覆盖率，不得编造，不得承诺排名或结果。"


def summarize_comparison(db: Session, owner: str, ids: list[str], client=None) -> tuple[CompareSummary, str]:
    base = compare_matches(db, owner, ids)
    items = []
    for report in base["matches"]:
        version = db.query(JobVersion).filter_by(id=report["job_version_id"], owner_id=owner).first()
        job = db.query(Job).filter_by(id=version.job_id, owner_id=owner).first() if version else None
        missing = [item["requirement_text"] for item in report["items"] if item["status"] == "missing_evidence"]
        unknown = [item["requirement_text"] for item in report["items"] if item["status"] == "unknown"]
        items.append({
            "match_id": report["id"],
            "job_title": job.title if job else "",
            "overall_score": report["overall_score"],
            "weighted_coverage": report["weighted_coverage"],
            "evidence_coverage": report["evidence_coverage"],
            "required_coverage": report["required_coverage"],
            "hard_status": report["hard_status"],
            "unknown_count": report["summary"].get("unknown_count", 0),
            "missing": missing,
            "unknown": unknown,
        })
    workflow_client = client or configured_client()
    result = workflow_client.run("compare_v1", {"matches": {"items": items}, "instruction": INSTRUCTION})
    return CompareSummary.model_validate(result), settings.dify_compare_version or "compare_v1"
