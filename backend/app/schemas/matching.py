from pydantic import BaseModel, ConfigDict, Field

# 这些请求契约拒绝未声明字段，并限制用户可控的权重范围。
class RequirementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = "other"; text: str = Field(min_length=1); weight: int = Field(default=1, ge=1, le=5); required: bool = False; source_quote: str | None = None; source: str = "user"; position: int = Field(default=0, ge=0)

class JobCreate(BaseModel):
    """创建岗位及其第一版可编辑 JD。

    jd_image 只收 data URL；前缀非法由服务端丢弃存 NULL（见 services.matching.clean_jd_image），
    这里只卡长度上限，超长直接 422，避免把超大图片写进库。
    """
    title: str
    jd_text: str = ""
    company: str = Field(default="", max_length=200)
    jd_image: str = Field(default="", max_length=1_200_000)

class JobVersionUpdate(BaseModel):
    """只更新草稿岗位版本的标题和原始 JD。

    company/jd_image 为 None 表示“本次不修改”（兼容旧调用方，避免清空已有值）；
    传空串表示显式清空。jd_image 同样只接受 image/jpeg|png|webp 的 data URL。
    """
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    jd_text: str
    company: str | None = Field(default=None, max_length=200)
    jd_image: str | None = Field(default=None, max_length=1_200_000)

class JobRequirementsIn(BaseModel):
    """在岗位版本确认前替换其要求列表。"""
    requirements: list[RequirementIn]

class MatchCreate(BaseModel):
    """指定已确认的简历版本和岗位版本生成确定性报告。"""
    model_config = ConfigDict(extra="forbid")
    resume_version_id: str
    job_version_id: str

class MatchOut(BaseModel):
    """定义稳定的报告结构；逐条证据指向已确认简历条目。"""
    model_config = ConfigDict(from_attributes=True)
    id: str; rule_version: str; overall_score: float | None; weighted_coverage: float; evidence_coverage: float; required_coverage: float; hard_status: str; confidence: float; summary: dict; items: list[dict]
