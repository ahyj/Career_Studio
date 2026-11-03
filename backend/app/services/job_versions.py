"""FUT-03：岗位版本历史/新建草稿/版本 diff。

版本只在用户显式点击“新建版本”时生成；从旧版复制 JD 与要求，用户再编辑。
匹配/投递始终引用 job_version_id，所以新建版本不会漂移旧报告。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Job, JobRequirement, JobVersion


def _summary(version: JobVersion) -> dict:
    """版本摘要；requirements_count 用关系长度，列表页不必展开逐条正文。"""
    return {
        "id": version.id,
        "number": version.number,
        "status": version.status,
        "title": version.title,
        "jd_text": version.jd_text,
        # JD 图片随版本保存：切换/新建版本后编辑区还能还原图片，否则图片只在当前内存里。
        "jd_image": version.jd_image,
        "requirements_count": len(version.requirements),
        "created_at": version.created_at,
        "confirmed_at": version.confirmed_at,
    }


def _owned_job(db: Session, owner: str, job_id: str) -> Job:
    # 回收站里的岗位不能再新建版本或查看版本历史。
    job = db.query(Job).filter(Job.id == job_id, Job.owner_id == owner, Job.deleted_at.is_(None)).first()
    if job is None:
        raise ValueError("job_not_found")
    return job


def active_job_version(db: Session, owner: str, version_id: str) -> JobVersion:
    """读取“父岗位未进回收站”的版本，父岗位软删除后版本一律等价不存在（404）。

    为什么在服务层统一判定：版本级读取/更新/要求/确认/对比/抽取都可能被直接 URL
    绕过 UI；错误码固定 job_version_not_found，不泄露存在性。
    """
    version = db.query(JobVersion).filter_by(id=version_id, owner_id=owner).first()
    if version is None or version.job.deleted_at is not None:
        raise ValueError("job_version_not_found")
    return version


def list_versions(db: Session, owner: str, job_id: str) -> list[dict]:
    """按 number 升序返回岗位版本摘要；岗位不属于当前 owner 时抛 job_not_found。"""
    _owned_job(db, owner, job_id)
    versions = db.query(JobVersion).filter_by(job_id=job_id, owner_id=owner).order_by(JobVersion.number).all()
    return [_summary(version) for version in versions]


def create_version(db: Session, owner: str, job_id: str, from_version_id: str) -> dict:
    """从同一岗位的指定版本复制出下一版 draft。

    为什么已有 draft 时拒绝：一个岗位同时只保留一份可编辑草稿，避免并行草稿分叉。
    要求复制为新 id 并保留 source：旧版本保持不可变，新草稿可独立编辑；
    source 记录“这条要求从哪来”，复制时改写会篡改历史来源。
    """
    job = _owned_job(db, owner, job_id)
    source = active_job_version(db, owner, from_version_id)
    if source.job_id != job.id:
        raise ValueError("job_version_not_found")
    if db.query(JobVersion).filter_by(job_id=job.id, owner_id=owner, status="draft").first():
        raise ValueError("job_version_draft_exists")
    next_number = max((version.number for version in job.versions), default=0) + 1
    version = JobVersion(owner_id=owner, job_id=job.id, number=next_number, status="draft", title=source.title, jd_text=source.jd_text, jd_image=source.jd_image)
    for requirement in source.requirements:
        version.requirements.append(JobRequirement(
            owner_id=owner,
            category=requirement.category,
            text=requirement.text,
            weight=requirement.weight,
            required=requirement.required,
            source_quote=requirement.source_quote,
            source=requirement.source,
            position=requirement.position,
        ))
    db.add(version)
    db.commit()
    db.refresh(version)
    result = _summary(version)
    result["requirements"] = [
        {
            "id": item.id,
            "category": item.category,
            "text": item.text,
            "weight": item.weight,
            "required": item.required,
            "source_quote": item.source_quote,
            "source": item.source,
            "position": item.position,
        }
        for item in version.requirements
    ]
    return result


def _requirement_key(requirement: JobRequirement) -> tuple[str, str]:
    return requirement.category, requirement.text


def _requirement_payload(requirement: JobRequirement) -> dict:
    return {
        "category": requirement.category,
        "text": requirement.text,
        "weight": requirement.weight,
        "required": requirement.required,
        "source_quote": requirement.source_quote,
        "source": requirement.source,
        "position": requirement.position,
    }


def diff_versions(db: Session, owner: str, left_id: str, right_id: str) -> dict:
    """比较两个岗位版本的标题、JD 与要求差异。

    要求按 category+text 匹配：跨版本复制会生成新 id，不能按 id 比较。
    changed 只关心内容字段（weight/required/source_quote/source）；position 变化只代表
    排序，不当作内容差异，避免拖动顺序就产生大量噪音。无变化时数组保持空数组。
    """
    left = active_job_version(db, owner, left_id)
    right = active_job_version(db, owner, right_id)
    left_map = {_requirement_key(row): row for row in left.requirements}
    right_map = {_requirement_key(row): row for row in right.requirements}
    added = [_requirement_payload(row) for key, row in right_map.items() if key not in left_map]
    removed = [_requirement_payload(row) for key, row in left_map.items() if key not in right_map]
    changed = []
    for key in left_map.keys() & right_map.keys():
        before, after = left_map[key], right_map[key]
        if (before.weight, before.required, before.source_quote, before.source) != (
            after.weight,
            after.required,
            after.source_quote,
            after.source,
        ):
            changed.append({"before": _requirement_payload(before), "after": _requirement_payload(after)})
    added.sort(key=lambda item: item["position"])
    removed.sort(key=lambda item: item["position"])
    changed.sort(key=lambda item: item["after"]["position"])
    return {
        "left_version_id": left.id,
        "right_version_id": right.id,
        "title": {"before": left.title, "after": right.title},
        "jd_text": {"before": left.jd_text, "after": right.jd_text},
        "requirements": {"added": added, "removed": removed, "changed": changed},
    }
