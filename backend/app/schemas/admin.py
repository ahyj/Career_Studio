"""V1.5 FUT-15 管理员请求体。"""
from pydantic import BaseModel, ConfigDict


class UserStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disabled: bool
