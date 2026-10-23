"""WF-02：把草稿岗位的 JD 交给 Dify 抽取要求候选。

只读 JobVersion 的 jd_text，不写数据库；输出经 JDExtractOutput 严格校验后再
返回给前端做人工审核。confirmed 岗位拒绝再抽取，避免覆盖已审核的要求。
"""
from app.core.config import settings
from app.integrations.dify import configured_client
from app.models import JobVersion
from app.schemas.jd_extract import JDExtractOutput

INSTRUCTION = "只抽取 JD 明确出现的要求；source_quote 必须为原文连续片段；不新增、不改写；无法判断时 needs_review=true。"


def extract_requirements(db, owner: str, job_version_id: str, client=None) -> tuple[JDExtractOutput, str]:
    version = db.query(JobVersion).filter_by(id=job_version_id, owner_id=owner).first()
    if version is None:
        raise ValueError("job_version_not_found")
    if version.status != "draft":
        raise ValueError("confirmed_job_immutable")
    if not (version.jd_text or "").strip():
        raise ValueError("jd_text_required")
    workflow_client = client or configured_client()
    result = workflow_client.run(
        "jd_extract_v1",
        {
            "jd_text": version.jd_text,
            "job_version_id": version.id,
            "schema_version": "jd_extract_v1",
            "instruction": INSTRUCTION,
        },
    )
    return JDExtractOutput.model_validate(result), settings.dify_jd_extract_version or "jd_extract_v1"
