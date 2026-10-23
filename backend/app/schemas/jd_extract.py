"""WF-02 JD 文本 → 结构化要求候选的严格输出契约。

只做候选，不直接写 requirements：source_quote 必须能回指 JD 原文，用户审核后
才通过现有 PUT /job-versions/{id}/requirements 保存。未知字段/非法枚举直接拒绝。
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExtractedRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["skill", "experience", "education", "language", "certificate", "soft", "other"]
    text: str = Field(min_length=1, max_length=500)
    weight: int = Field(ge=1, le=5)
    required: bool
    source_quote: str = Field(min_length=1, max_length=500)
    confidence: Literal["high", "medium", "low"]
    needs_review: bool


class JDExtractOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
