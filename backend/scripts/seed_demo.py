"""生成一套可直接演示的本地数据（简历/岗位/匹配/投递）。

用法（在 backend 目录）：
    uv run alembic upgrade head
    uv run python scripts/seed_demo.py

只写本地开发库；不调用真实 Dify，也不生成 PDF（PDF 需要浏览器，进文档工作室点一次即可）。
脚本可重复执行：每次创建新的演示简历/岗位，便于对比，不会覆盖已有数据。
"""
import json
import sys
from pathlib import Path

# 允许 `uv run python scripts/seed_demo.py` 直接导入 app。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import SessionLocal  # noqa: E402
from app.models import Job, JobRequirement, JobVersion, Resume, ResumeItem, ResumeVersion  # noqa: E402
from app.services.matching import create_match  # noqa: E402

OWNER = "local-owner"


def main() -> None:
    with SessionLocal() as session:
        resume = Resume(owner_id=OWNER, title="演示简历")
        version = ResumeVersion(owner_id=OWNER, number=1, title="演示简历")
        resume.versions = [version]
        version.items = [
            ResumeItem(owner_id=OWNER, item_type="basics", position=0, data={"name": "张明", "title": "后端工程师", "city": "上海", "email": "zhangming@example.com"}),
            ResumeItem(owner_id=OWNER, item_type="summary", position=1, data={"text": "五年的后端开发经验，关注系统稳定性与交付效率。"}),
            ResumeItem(owner_id=OWNER, item_type="experience", position=2, data={"company": "示例科技", "role": "高级后端工程师", "period": "2021 - 至今", "bullets": ["重构订单系统，接口平均延迟从 320ms 降至 90ms。", "主导 PostgreSQL 分库方案，支撑日均 200 万订单。"]}),
            ResumeItem(owner_id=OWNER, item_type="project", position=3, data={"name": "统一任务平台", "period": "2023", "tech": ["FastAPI", "PostgreSQL"], "text": "设计租约、取消与重试机制。"}),
            ResumeItem(owner_id=OWNER, item_type="skills", position=4, data={"skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes"]}),
        ]
        session.add(resume)
        session.flush()
        version.status = "confirmed"

        job = Job(owner_id=OWNER, title="高级后端工程师")
        job_version = JobVersion(owner_id=OWNER, number=1, title="高级后端工程师", jd_text="负责交易系统后端，要求熟悉 Python/FastAPI 与 PostgreSQL。", status="confirmed")
        job_version.requirements = [
            JobRequirement(owner_id=OWNER, category="skill", text="熟悉 Python", weight=3, required=True, position=0, source="user"),
            JobRequirement(owner_id=OWNER, category="skill", text="PostgreSQL", weight=2, required=True, position=1, source="user"),
            JobRequirement(owner_id=OWNER, category="experience", text="3 年以上后端经验", weight=2, required=False, position=2, source="user"),
            JobRequirement(owner_id=OWNER, category="skill", text="Kubernetes", weight=1, required=False, position=3, source="user"),
        ]
        job.versions = [job_version]
        session.add(job)
        session.commit()

        match = create_match(session, OWNER, version.id, job_version.id)
        print(json.dumps({"resume_id": resume.id, "resume_version_id": version.id, "job_id": job.id, "job_version_id": job_version.id, "match_id": match.id}, ensure_ascii=False, indent=2))
        print("演示数据已写入；打开 /documents 生成 PDF，或 /applications 创建投递。")


if __name__ == "__main__":
    main()
