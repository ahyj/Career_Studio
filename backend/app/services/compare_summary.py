"""AI 对比摘要（可选 A3）：把 2–3 份已算好的报告交给 Dify 做只读摘要。

不重新打分、不改匹配报告；输出严格 JSON，失败由上层 fail-closed。
每次成功/失败都写一条 AI 账本（AIPreparation + AIRun + AIRunStep），
只存哈希与元数据，不存岗位/简历正文，保证可复盘但不扩大数据面。
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import timedelta

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.dify import configured_client
from app.models import AIPreparation, AIRun, AIRunStep, Job, JobVersion
from app.models.entities import now
from app.schemas.compare_summary import CompareSummary
from app.services.compare import compare_matches

INSTRUCTION = "只基于输入的现有指标与条目做对比摘要；不得重算/修改分数或覆盖率，不得编造，不得承诺排名或结果。"
COMPARE_WORKFLOW = "compare_v1"
COMPARE_TASK_TYPE = "compare_summary"


def _hash(value) -> str:
    """只把稳定哈希写账本，避免记录岗位/匹配正文。"""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _error_code(exc) -> str:
    """统一错误码：Dify/业务错误用自带 code，Schema 错误单独区分。"""
    return getattr(exc, "code", "ai_schema_error" if isinstance(exc, ValidationError) else "ai_provider_error")


def summarize_comparison(db: Session, owner: str, ids: list[str], client=None) -> tuple[CompareSummary, str, str]:
    """生成只读对比摘要，并返回 (摘要, workflow 版本, 账本 run_id)。

    账本在调用 Dify 前创建；成功写 output_hash，失败写 error_code，
    两种结果都保留 duration/model/tokens/engine_run_id，便于复盘与降级判断。
    """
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
    workflow_version = settings.dify_compare_version or COMPARE_WORKFLOW
    input_payload = {"matches": {"items": items}, "instruction": INSTRUCTION}
    input_hash = _hash(input_payload)
    # 快照只存匹配 id：AI 输入本身含岗位/要求文本，账本不复制正文，只留输入哈希。
    preparation = AIPreparation(
        owner_id=owner,
        task_type=COMPARE_TASK_TYPE,
        scope={"match_ids": list(ids)},
        content_hash=input_hash,
        workflow_version=workflow_version,
        expires_at=now() + timedelta(minutes=15),
        confirmed_at=now(),
    )
    db.add(preparation)
    db.flush()
    run = AIRun(
        owner_id=owner,
        preparation_id=preparation.id,
        status="running",
        provider=settings.ai_provider,
        workflow_version=workflow_version,
        input_hash=input_hash,
        started_at=now(),
    )
    db.add(run)
    db.flush()
    step = AIRunStep(
        run_id=run.id,
        step_no=1,
        step=COMPARE_WORKFLOW,
        workflow_version=workflow_version,
        status="running",
        input_hash=input_hash,
    )
    db.add(step)
    db.commit()

    started = time.perf_counter()
    metas: list[dict] = []
    try:
        workflow_client = client or configured_client()
        result = workflow_client.run(COMPARE_WORKFLOW, input_payload)
        metas.append(getattr(workflow_client, "last_meta", {}) or {})
        summary = CompareSummary.model_validate(result)
        output_hash = _hash(summary.model_dump())
        step.status = "succeeded"
        step.output_hash = output_hash
        run.status = "succeeded"
        run.output_hash = output_hash
        return summary, workflow_version, run.id
    except Exception as exc:
        code = _error_code(exc)
        run.status = "failed"
        run.error_code = code
        step.status = "failed"
        step.error_code = code
        raise
    finally:
        # 失败也要落账：先提交账本再让异常冒泡，避免“报错但查不到运行记录”。
        meta = metas[0] if metas else {}
        if meta:
            run.model = str(meta.get("model") or "") or run.model
            run.tokens = int(meta.get("tokens") or 0)
            run.engine_run_id = str(meta.get("engine_run_id") or "") or run.engine_run_id
        run.finished_at = now()
        run.duration_ms = int((time.perf_counter() - started) * 1000)
        step.duration_ms = run.duration_ms
        db.commit()
