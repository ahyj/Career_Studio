"""真实 Dify smoke：用临时库跑一次完整 AI 闭环（suggest → A6 → 决定 → apply draft）。

前置：
- 根 .env / backend/.env 已填 DIFY_BASE_URL、WF-04 suggest、A6 fact_audit 的
  API Key/版本/published/evaluated；
- Dify 中三个 workflow 已发布；WF-04/A6 已跑过评估集。
- 本脚本会真实调用 Dify 与云模型，产生少量调用费用；CI 不执行。

用法（backend 目录）：
    uv run python scripts/dify_smoke.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# 必须在导入 app 前固定临时库/存储，避免碰开发库；Dify 变量由 .env 提供。
temp_root = Path(tempfile.mkdtemp(prefix="career-dify-smoke-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(temp_root / 'smoke.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(temp_root / "storage")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

config = Config(str(BACKEND / "alembic.ini"))
config.set_main_option("script_location", str(BACKEND / "alembic"))
config.set_main_option("prepend_sys_path", str(BACKEND))
config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
command.upgrade(config, "head")

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.integrations.dify import DifyClient, DifyError  # noqa: E402
from app.models import AIRunStep, AISuggestion, Job, JobRequirement, JobVersion, Resume, ResumeItem, ResumeVersion  # noqa: E402
from app.services.ai import apply_suggestions, decide, prepare, queue_run, run_ai  # noqa: E402
from app.services.matching import create_match  # noqa: E402
from app.services.resumes import confirm as confirm_resume  # noqa: E402


def readiness_errors() -> list[str]:
    """只检查“是否缺失/未置位”，不打印任何密钥值。"""
    checks = {
        "DIFY_BASE_URL": bool(settings.dify_base_url),
        "DIFY_SUGGEST_API_KEY": bool(settings.dify_suggest_api_key),
        "DIFY_SUGGEST_VERSION": bool(settings.dify_suggest_version),
        "DIFY_SUGGEST_PUBLISHED=true": settings.dify_suggest_published,
        "DIFY_SUGGEST_EVALUATED=true": settings.dify_suggest_evaluated,
        "DIFY_AUDIT_API_KEY": bool(settings.dify_audit_api_key),
        "DIFY_AUDIT_VERSION": bool(settings.dify_audit_version),
        "DIFY_AUDIT_PUBLISHED=true": settings.dify_audit_published,
        "DIFY_AUDIT_EVALUATED=true": settings.dify_audit_evaluated,
    }
    return [name for name, ok in checks.items() if not ok]


def seed(db, owner: str) -> tuple[ResumeVersion, JobVersion, object]:
    """临时库里的最小 confirmed 简历 + 岗位 + 匹配，供建议/A6 使用。"""
    resume = Resume(owner_id=owner, title="Dify smoke 简历")
    version = ResumeVersion(owner_id=owner, number=1, title="Dify smoke 简历")
    resume.versions = [version]
    version.items = [
        ResumeItem(owner_id=owner, item_type="basics", data={"name": "张明", "title": "后端工程师"}, position=0),
        ResumeItem(owner_id=owner, item_type="summary", data={"text": "五年的后端开发经验，负责订单系统重构。"}, position=1),
        ResumeItem(owner_id=owner, item_type="experience", data={"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统，接口延迟从 320ms 降至 90ms。"]}, position=2),
        ResumeItem(owner_id=owner, item_type="skills", data={"skills": ["Python", "FastAPI", "PostgreSQL"]}, position=3),
    ]
    db.add(resume)
    db.flush()
    confirm_resume(db, version)

    job = Job(owner_id=owner, title="Dify smoke 岗位")
    job_version = JobVersion(owner_id=owner, number=1, title="Dify smoke 岗位", jd_text="负责后端服务，要求熟悉 Python 与 PostgreSQL。")
    job_version.requirements = [
        JobRequirement(owner_id=owner, category="skill", text="熟悉 Python", weight=3, required=True, position=0, source="user"),
        JobRequirement(owner_id=owner, category="skill", text="PostgreSQL", weight=2, required=True, position=1, source="user"),
    ]
    job.versions = [job_version]
    db.add(job)
    db.commit()
    job_version.status = "confirmed"
    db.commit()
    match = create_match(db, owner, version.id, job_version.id)
    return version, job_version, match


def main() -> int:
    missing = readiness_errors()
    if missing:
        print("Dify 配置未就绪，缺少/未置位：")
        for name in missing:
            print(f"  - {name}")
        print("请先在 .env 补齐并确认应用已发布、评估后，再运行本脚本。")
        return 1

    db = SessionLocal()
    try:
        version, job_version, match = seed(db, settings.owner_id)
        item_ids = [item.id for item in version.items if item.visible]
        preparation = prepare(db, settings.owner_id, version.id, item_ids, True, match.id, False)
        run = queue_run(db, settings.owner_id, preparation.id)
        print(f"run queued: {run.id} ({len(item_ids)} items, workflow={run.workflow_version})")
        run_ai(db, settings.owner_id, run.id, client=DifyClient())

        db.refresh(run)
        if run.status != "succeeded":
            print(json.dumps({"run_id": run.id, "status": run.status, "error_code": run.error_code}, ensure_ascii=False))
            return 2

        suggestions = db.query(AISuggestion).filter_by(run_id=run.id).all()
        steps = db.query(AIRunStep).filter_by(run_id=run.id).order_by(AIRunStep.step_no).all()
        summary = {
            "run_id": run.id,
            "status": run.status,
            "provider": run.provider,
            "workflow_version": run.workflow_version,
            "model": run.model,
            "prompt_set_version": run.prompt_set_version,
            "input_hash": run.input_hash,
            "tokens": run.tokens,
            "engine_run_id": run.engine_run_id,
            "duration_ms": run.duration_ms,
            "suggestions": len(suggestions),
            "audit_statuses": {status: sum(1 for item in suggestions if item.audit_status == status) for status in sorted({item.audit_status for item in suggestions})},
            "types": {kind: sum(1 for item in suggestions if item.suggestion_type == kind) for kind in sorted({item.suggestion_type for item in suggestions})},
            "questions": len(run.questions or []),
            "no_suggestion": len(run.no_suggestion or []),
            "steps": [{"step": step.step, "status": step.status, "error_code": step.error_code, "duration_ms": step.duration_ms} for step in steps],
        }

        # 优先接受“可改写且非新增事实”的建议；none 只能拒绝，不能应用。
        usable = [item for item in suggestions if item.audit_status == "passed" and not item.decision and item.suggestion_type != "none" and not item.fact_adding]
        rejectable = [item for item in suggestions if not item.decision and item.suggestion_type == "none"]
        if usable:
            target = usable[0]
            decide(db, settings.owner_id, target.id, "accepted")
            applied = apply_suggestions(db, settings.owner_id, version.id, [target.id])
            summary["decided"] = {"suggestion_id": target.id, "decision": "accepted"}
            summary["applied_draft_version_id"] = getattr(applied, "id", None)
        elif rejectable:
            target = rejectable[0]
            decide(db, settings.owner_id, target.id, "rejected")
            summary["decided"] = {"suggestion_id": target.id, "decision": "rejected"}
            summary["note"] = "本次只有 none 建议，已按规则拒绝，不生成 draft"
        else:
            summary["decided"] = None
            summary["note"] = "没有可接受建议；只记录 suggest/A6 结果"

        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (DifyError, ValueError) as error:
        print(json.dumps({"status": "failed", "error": getattr(error, "code", str(error))}, ensure_ascii=False))
        return 3
    finally:
        db.close()
        import shutil

        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
