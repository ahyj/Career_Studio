"""V1.5 内容工作流的 Dify 输出契约（cover_v1 / interview_v1 / profile_v1）。

边界：
- 这里只校验“模型返回的结构”，不代表内容已获信任；来源 ID 是否属于本次投递、
  是否编造事实，仍由 services 层按数据库行做二次校验；
- 所有模型 extra=forbid：Dify 多返回字段一律拒绝，避免未知字段被静默落库；
- 字段上限与 API 契约保持一致，模型超长/超量时直接失败并走确定性 fallback。
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CoverAIParagraph(BaseModel):
    """求职信单段：正文 + 来源条目/要求 ID；空来源表示问候/结尾等非事实段。"""
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)
    source_item_ids: list[str] = Field(default_factory=list, max_length=20)
    source_requirement_ids: list[str] = Field(default_factory=list, max_length=20)


class CoverAIOut(BaseModel):
    """A10 输出：最多 5 段，避免把简历全文搬进求职信；caveats 只做提示。"""
    model_config = ConfigDict(extra="forbid")
    paragraphs: list[CoverAIParagraph] = Field(min_length=1, max_length=5)
    caveats: list[str] = Field(default_factory=list, max_length=10)


class InterviewAIStar(BaseModel):
    """STAR 提纲四项；无事实依据的字段必须留空，由 need_fact 标出需补事实。"""
    model_config = ConfigDict(extra="forbid")
    situation: str = Field(default="", max_length=2000)
    task: str = Field(default="", max_length=2000)
    action: str = Field(default="", max_length=2000)
    result: str = Field(default="", max_length=2000)


class InterviewAIQuestion(BaseModel):
    """单个面试问题；evidence_ids 稍后必须能在该投递版本里找到。"""
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    star: InterviewAIStar = Field(default_factory=InterviewAIStar)
    need_fact: bool = False


class InterviewAIOut(BaseModel):
    """A9 输出：问题 + 事实缺口；不预测面试结果。"""
    model_config = ConfigDict(extra="forbid")
    questions: list[InterviewAIQuestion] = Field(min_length=1, max_length=20)
    weaknesses: list[str] = Field(default_factory=list, max_length=20)


class ProfileAIQuestion(BaseModel):
    """A4 单个补全问题；requirement_id 必须来自该匹配报告的缺口。"""
    model_config = ConfigDict(extra="forbid")
    requirement_id: str = Field(min_length=1, max_length=36)
    requirement_text: str = Field(min_length=1, max_length=2000)
    question: str = Field(min_length=1, max_length=1000)
    # 只允许两种缺口状态：matched/partial 不需要补全，模型返回即视为越界。
    status: Literal["missing_evidence", "unknown"]


class ProfileAIOut(BaseModel):
    """A4 输出：最多 8 个问题，与一屏可处理的数量对齐。"""
    model_config = ConfigDict(extra="forbid")
    questions: list[ProfileAIQuestion] = Field(default_factory=list, max_length=8)


class ContentAuditViolation(BaseModel):
    """单条审计结论；message 是对用户可读的边界说明，不含正文全文。"""
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)


class ContentAuditOut(BaseModel):
    """A6-CONTENT 输出：passed/warning/blocked；blocked 必须至少一条 violation。"""
    model_config = ConfigDict(extra="forbid")
    status: Literal["passed", "warning", "blocked"]
    violations: list[ContentAuditViolation] = Field(default_factory=list, max_length=20)

