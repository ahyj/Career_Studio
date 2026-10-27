"""V1.5 FUT-14 批量导入/匹配请求体。"""
from pydantic import BaseModel, ConfigDict, Field


class BatchJobItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    jd_text: str = Field(min_length=1, max_length=20000)


class BatchJobsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jobs: list[BatchJobItem] = Field(min_length=1, max_length=10)


class BatchMatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_version_id: str
    job_version_ids: list[str] = Field(min_length=1, max_length=10)
