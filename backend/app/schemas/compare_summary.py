"""AI 对比摘要（可选 A3）：严格只读输出，不改分数、不承诺排名。"""
from pydantic import BaseModel, ConfigDict, Field


class ComparePriority(BaseModel):
    model_config = ConfigDict(extra="forbid")
    match_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)


class CompareSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=2000)
    priorities: list[ComparePriority] = Field(default_factory=list, max_length=3)
    caveats: list[str] = Field(default_factory=list, max_length=10)


class CompareSummaryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=2, max_length=3)
