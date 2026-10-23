"""文档渲染 API 的请求/响应模型。"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentCreateIn(BaseModel):
    """提交一次 PDF 渲染：模板版本必填，版式参数先按原样保存。"""
    model_config = ConfigDict(extra="forbid")
    template_version_id: str = Field(min_length=1, max_length=36)
    options: dict = Field(default_factory=dict)


class DocumentOut(BaseModel):
    """文档记录；PDF 二进制通过 /documents/{id}/pdf 授权下载。"""
    model_config = ConfigDict(from_attributes=True)
    id: str
    resume_version_id: str
    template_version_id: str
    file_id: str | None = None
    status: str
    page_count: int | None = None
    options: dict
    created_at: datetime
    ready_at: datetime | None = None
