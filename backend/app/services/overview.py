"""工作台与设置页的只读聚合数据。

为什么放服务层：工作台要跨简历/岗位/匹配/文档/投递统计，路由只做 HTTP；
所有查询带 owner_id，且只返回计数/状态，不返回正文，避免首页意外泄露内容。
"""
from sqlalchemy.orm import Session
from urllib.parse import urlsplit

from app.core.config import settings
from app.models import Application, Document, Job, JobVersion, Match, Resume, ResumeVersion


def overview(db: Session, owner: str) -> dict:
    """首页概览：计数 + 最近投递 + 待办提示，够用即可，不做分析报表。

    回收站里的简历/岗位（及其版本、匹配、文档）不计入统计，避免首页把已删除
    对象当成“还在用”的数据。
    """
    resumes = db.query(Resume).filter(Resume.owner_id == owner, Resume.deleted_at.is_(None)).count()
    confirmed_versions = (
        db.query(ResumeVersion)
        .join(Resume, Resume.id == ResumeVersion.resume_id)
        .filter(ResumeVersion.owner_id == owner, ResumeVersion.status == "confirmed", Resume.deleted_at.is_(None))
        .count()
    )
    jobs = db.query(Job).filter(Job.owner_id == owner, Job.deleted_at.is_(None)).count()
    confirmed_jobs = (
        db.query(JobVersion)
        .join(Job, Job.id == JobVersion.job_id)
        .filter(JobVersion.owner_id == owner, JobVersion.status == "confirmed", Job.deleted_at.is_(None))
        .count()
    )
    matches = (
        db.query(Match)
        .join(ResumeVersion, ResumeVersion.id == Match.resume_version_id)
        .join(Resume, Resume.id == ResumeVersion.resume_id)
        .join(JobVersion, JobVersion.id == Match.job_version_id)
        .join(Job, Job.id == JobVersion.job_id)
        .filter(Match.owner_id == owner, Resume.deleted_at.is_(None), Job.deleted_at.is_(None))
        .count()
    )
    ready_documents = (
        db.query(Document)
        .join(ResumeVersion, ResumeVersion.id == Document.resume_version_id)
        .join(Resume, Resume.id == ResumeVersion.resume_id)
        .filter(Document.owner_id == owner, Document.status == "ready", Resume.deleted_at.is_(None))
        .count()
    )
    applications = db.query(Application).filter_by(owner_id=owner).all()

    by_status: dict[str, int] = {}
    for application in applications:
        by_status[application.status] = by_status.get(application.status, 0) + 1

    recent = sorted(applications, key=lambda item: item.created_at, reverse=True)[:5]
    return {
        "resumes": resumes,
        "confirmed_versions": confirmed_versions,
        "jobs": jobs,
        "confirmed_job_versions": confirmed_jobs,
        "matches": matches,
        "ready_documents": ready_documents,
        "applications": len(applications),
        "applications_by_status": by_status,
        "recent_applications": [
            {
                "id": application.id,
                "status": application.status,
                "job_id": application.job_id,
                "created_at": application.created_at,
            }
            for application in recent
        ],
        "next_actions": _next_actions(resumes, confirmed_versions, jobs, confirmed_jobs, matches, ready_documents, len(applications)),
    }


def _next_actions(resumes: int, confirmed_versions: int, jobs: int, confirmed_jobs: int, matches: int, documents: int, applications: int) -> list[dict]:
    """按“当前最缺的一步”给 1–3 条引导，不堆砌所有功能。"""
    actions = []
    if resumes == 0:
        actions.append({"key": "create_resume", "label": "创建第一份简历", "to": "/resumes"})
    elif confirmed_versions == 0:
        actions.append({"key": "confirm_resume", "label": "确认一个简历版本", "to": "/resumes"})
    if jobs == 0:
        actions.append({"key": "create_job", "label": "录入一个岗位 JD", "to": "/jobs"})
    elif confirmed_jobs == 0:
        actions.append({"key": "confirm_job", "label": "确认岗位要求", "to": "/jobs"})
    if confirmed_versions and confirmed_jobs and matches == 0:
        actions.append({"key": "run_match", "label": "生成第一份匹配报告", "to": "/jobs"})
    if confirmed_versions and documents == 0:
        actions.append({"key": "render_pdf", "label": "生成一份 PDF", "to": "/documents"})
    if confirmed_versions and confirmed_jobs and applications == 0:
        actions.append({"key": "create_application", "label": "创建第一条投递", "to": "/applications"})
    return actions[:3]


def meta() -> dict:
    """设置/关于页数据：只暴露配置“是否就绪”，绝不下发 API Key 或密钥。"""
    return {
        "name": "Career Studio",
        "version": "0.1.0-mvp",
        "user_mode": "local-single-user",
        "ai": {
            "provider": settings.ai_provider,
            "deployment": settings.dify_deployment,
            # 用户已确认 V1.1 只从环境变量读配置；页面只读展示，不提供写 Key。
            "source": "environment",
            "env_only": True,
            "base_url_host": urlsplit(settings.dify_base_url).hostname or "",
            "workflow_mapping": {
                "suggest": "suggest_v1",
                "audit": "fact_audit_v1",
                "jd_extract": "jd_extract_v1",
            },
            "suggest": {
                "configured": bool(settings.dify_suggest_api_key),
                "published": settings.dify_suggest_published,
                "evaluated": settings.dify_suggest_evaluated,
                "version": settings.dify_suggest_version or "",
            },
            "audit": {
                "configured": bool(settings.dify_audit_api_key),
                "published": settings.dify_audit_published,
                "evaluated": settings.dify_audit_evaluated,
                "version": settings.dify_audit_version or "",
            },
        },
        "privacy": {
            "send_scope": "仅用户勾选的简历条目与岗位要求",
            "contact_default": "默认不包含联系方式，需显式勾选",
            "original_files": "不上传原文件给 Dify",
            "retention": "准备快照有 TTL，过期需重新确认",
        },
        "stack": ["Vue 3", "Element Plus", "FastAPI", "PostgreSQL", "Dify", "Playwright"],
    }
