"""认证请求/响应 Schema；密码只在请求体出现，响应永不返回 hash。"""
from pydantic import BaseModel, ConfigDict, Field


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class DeleteAccountIn(BaseModel):
    """注销账号必须同时给出密码与固定确认文字，避免误触。"""
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=128)
    confirm: str = Field(min_length=1, max_length=20)


class UserOut(BaseModel):
    id: str
    username: str
    role: str
    must_change_password: bool

    @classmethod
    def from_user(cls, user):
        return cls(id=user.id, username=user.username, role=user.role, must_change_password=user.must_change_password)
