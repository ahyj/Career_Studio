"""面试准备 API 的请求/响应模型（V1.5 FUT-12）。

契约要点：
- 问题只带 question/evidence_ids/star/need_fact，不允许客户端塞未知字段（extra=forbid）；
- PATCH 只允许改 questions/weaknesses，两者都可选；
- 不做 status 输入：当前版本不提供确认，状态由服务端固定为 draft。
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InterviewStarIn(BaseModel):
    """STAR 提纲四项；无事实依据的字段留空，由 need_fact 标记需补事实。"""
    model_config = ConfigDict(extra="forbid")
    situation: str = Field(default="", max_length=2000)
    task: str = Field(default="", max_length=2000)
    action: str = Field(default="", max_length=2000)
    result: str = Field(default="", max_length=2000)


class InterviewQuestionIn(BaseModel):
    """单个问题：证据 ID 必须来自该投递固定版本的条目/要求，可为空。"""
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    star: InterviewStarIn = Field(default_factory=InterviewStarIn)
    need_fact: bool = False
    # 用户自己的练习标注，不是 AI 判断；todo 表示还没看。
    practice_status: Literal["todo", "cannot", "need_fact", "ready"] = "todo"


class InterviewPrepUpdateIn(BaseModel):
    """PATCH 请求体：只允许改 draft 的问题/缺口清单。"""
    model_config = ConfigDict(extra="forbid")
    questions: list[InterviewQuestionIn] | None = Field(default=None, max_length=20)
    weaknesses: list[str] | None = Field(default=None, max_length=20)


class InterviewQuestionOut(InterviewQuestionIn):
    """响应问题与请求结构一致，便于前端原样回传编辑。"""


class InterviewPrepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    application_id: str
    job_version_id: str
    resume_version_id: str
    status: str
    questions: list[InterviewQuestionOut] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    # 生成期提示：Dify 不可用/校验失败时为 ai_fallback；历史读取为空列表。
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
