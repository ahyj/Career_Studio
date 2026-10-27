"""资料补全 API 的请求模型（V1.5 FUT-13）。

契约要点：
- answers 只接受 requirement_id/text，拒绝未知字段（extra=forbid）；
- 不在模型层限制 text 非空：空文本要返回固定业务错误 profile_answers_empty（400），
  而不是 Pydantic 的 422，前端才能按同一错误码提示；
- requirement_id 只用于前端把回答对齐到具体问题，本轮不写入简历条目
  （条目只保存用户填写的 text，避免把未证实的要求当成事实）。
"""
from pydantic import BaseModel, ConfigDict


class ProfileAnswerIn(BaseModel):
    """单条回答；requirement_id 可为空，表示用户自由补充。"""
    model_config = ConfigDict(extra="forbid")
    requirement_id: str | None = None
    text: str


class ProfileDraftIn(BaseModel):
    """生成草稿的请求体；answers 为空由服务层判 400，不在这里做 422。"""
    model_config = ConfigDict(extra="forbid")
    answers: list[ProfileAnswerIn]
