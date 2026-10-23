"""投递 API 的请求/响应模型；状态枚举与 docs/02 §5.6 对齐。"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ApplicationStatus = Literal[
    "pending", "applied", "screening", "assessment", "interview", "offer", "rejected", "withdrawn"
]


class ApplicationCreateIn(BaseModel):
    """创建投递：固定引用岗位版本/简历版本，PDF 可选（无 PDF 标记待补材料）。"""
    model_config = ConfigDict(extra="forbid")
    job_version_id: str = Field(min_length=1, max_length=36)
    resume_version_id: str = Field(min_length=1, max_length=36)
    document_id: str | None = Field(default=None, max_length=36)
    channel: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    applied_at: datetime | None = None


class ApplicationStatusIn(BaseModel):
    """只允许改状态并追加一条备注；历史事件不可编辑。"""
    model_config = ConfigDict(extra="forbid")
    status: ApplicationStatus
    note: str | None = Field(default=None, max_length=1000)


class ApplicationEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    from_status: str | None = None
    to_status: str
    note: str | None = None
    created_at: datetime


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    job_id: str
    job_version_id: str
    resume_version_id: str
    document_id: str | None = None
    status: str
    applied_at: datetime | None = None
    channel: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    events: list[ApplicationEventOut] = Field(default_factory=list)
