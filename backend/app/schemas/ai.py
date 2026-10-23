"""Step 4 的 AI 输入、输出和人工决定契约。

字段以 docs/03 §10.2 的 JSON Schema 为正式契约（用户 2026-10-23 确认）：
§5.4、§8.7 与 §10.2 有差异时按 §10.2 冻结，避免同一契约出现两种写法。
"""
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
    # §10.2 的 enum 含 none；§5.4 定义 none = 不建议改/信息不足，仍需结构化返回。
    # 必须显式给出：若保留默认值 rewrite，模型漏字段会被静默当成改写建议，
    # 用户就无法识别“本来就不该改”的条目，也绕过了 none 的人工拒绝语义。
    suggestion_type: Literal["rewrite", "add_fact", "reorder", "summary", "none"]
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
    # §5.4 示例只含 requirement_id + question、没有 rationale，§10.2 也未定义该字段，
    # 故本次只按 §10.2 放松 rationale 必填；§5.4 的 requirement_id 与后端 item_id
    # 命名差异属遗留问题，本次不处理，避免一次改动同时动契约和字段语义。
    # 可选不等于可空串：给了 rationale 就必须是能解释提问理由的非空文本。
    rationale: str | None = Field(default=None, min_length=1, max_length=1000)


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
    # §10.2 中 value 可选，只记录触发违规的片段；§8.7 示例 value="40%"。
    # 可选但拒绝空串：省略 value 表示“没有具体片段”，而 "" 是“给了片段却为空”，
    # 后者既无法定位问题，也会让审计记录出现无意义字段，故按非法输入处理。
    value: str | None = Field(default=None, min_length=1, max_length=200)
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
