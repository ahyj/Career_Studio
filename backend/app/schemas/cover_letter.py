"""求职信 API 的请求/响应模型（V1.5 FUT-11）。

契约要点：
- 段落只带 text 与来源 ID 列表，不允许客户端塞未知字段（extra=forbid）；
- PATCH 三个字段全部可选，可只改标题/全文/段落之一；
- 不做 status 输入：当前版本不提供确认，状态由服务端固定为 draft。
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CoverLetterParagraphIn(BaseModel):
    """单段：正文 + 来源条目/要求 ID；空来源表示问候/结尾等非事实段。"""
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)
    source_item_ids: list[str] = Field(default_factory=list)
    source_requirement_ids: list[str] = Field(default_factory=list)


class CoverLetterUpdateIn(BaseModel):
    """PATCH 请求体：只允许改 draft 的标题/全文/段落。

    content 与 paragraphs 可分开提交：只传 paragraphs 时服务端会按段落重排全文，
    只传 content 时保留段落来源不动，方便用户直接改整篇措辞。
    """
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    paragraphs: list[CoverLetterParagraphIn] | None = None


class CoverLetterParagraphOut(CoverLetterParagraphIn):
    """响应段落与请求结构一致，便于前端原样回传编辑。"""


class CoverLetterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    application_id: str
    job_version_id: str
    resume_version_id: str
    title: str
    content: str
    paragraphs: list[CoverLetterParagraphOut] = Field(default_factory=list)
    status: str
    # 生成期提示：Dify 不可用/校验失败时为 ai_fallback；历史读取为空列表。
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
