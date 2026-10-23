"""Step 4 的 AI 输入、输出和人工决定契约。"""
from typing import Literal
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PreparationIn(BaseModel):
    """声明用户选择的简历条目，并记录发送前确认。"""

    model_config = ConfigDict(extra="forbid")
    task_type: Literal["suggest"] = "suggest"
    item_ids: list[str] = Field(default_factory=list)
    confirmed: bool = False
    include_contact: bool = False
    match_id: str | None = None


class PreparationOut(BaseModel):
    """向前端展示范围和脱敏元数据，不返回密钥。"""

    model_config = ConfigDict(from_attributes=True)
    id: str
    task_type: str
    scope: dict
    content_hash: str
    workflow_version: str
    expires_at: datetime
    confirmed_at: datetime | None
    consumed_at: datetime | None


class SuggestionOut(BaseModel):
    """生产 Workflow 的单条建议；未知字段必须拒绝。"""

    model_config = ConfigDict(extra="forbid")
    item_id: str
    field: str = Field(min_length=1, max_length=100)
    requirement_id: str | None = None
    suggestion_type: Literal["rewrite", "add_fact", "reorder", "summary"] = "rewrite"
    before_text: str = Field(max_length=12000)
    after_text: str = Field(max_length=12000)
    rationale: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1)
    risk_level: Literal["low", "medium", "high"]
    fact_adding: bool


class SuggestionOutput(BaseModel):
    """WF-04 输出集合；问题和无法建议项保留结构化结果。"""

    model_config = ConfigDict(extra="forbid")
    suggestions: list[SuggestionOut] = Field(default_factory=list)
    questions: list["SuggestionQuestion"] = Field(default_factory=list)
    no_suggestion: list["NoSuggestion"] = Field(default_factory=list)


class SuggestionQuestion(BaseModel):
    """需要用户补充的事实问题。"""

    model_config = ConfigDict(extra="forbid")
    item_id: str | None = None
    question: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=1000)


class NoSuggestion(BaseModel):
    """保留当前不适合改写的要求及原因。"""

    model_config = ConfigDict(extra="forbid")
    requirement_id: str | None = None
    reason: str = Field(min_length=1, max_length=1000)


class AuditViolation(BaseModel):
    """A6 单条违规摘要，不保存模型正文。"""

    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=80)
    field: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=500)
    severity: Literal["low", "medium", "high"]


class AuditOutput(BaseModel):
    """独立 fact_audit_v1 的严格输出。"""

    model_config = ConfigDict(extra="forbid")
    status: Literal["passed", "warning", "blocked"]
    violations: list[AuditViolation] = Field(default_factory=list)


class RunCreateIn(BaseModel):
    """确认后创建一次异步 AI 运行。"""

    model_config = ConfigDict(extra="forbid")
    preparation_id: str


class DecisionIn(BaseModel):
    """记录逐条人工决定；修改必须携带修改后的文本。"""

    model_config = ConfigDict(extra="forbid")
    decision: Literal["accepted", "modified", "rejected"]
    edited_text: str | None = Field(default=None, max_length=12000)
    fact_confirmed: bool = False


class ApplyIn(BaseModel):
    """声明要应用的同一运行中的建议集合。"""

    model_config = ConfigDict(extra="forbid")
    version_id: str
    suggestion_ids: list[str] = Field(min_length=1)
