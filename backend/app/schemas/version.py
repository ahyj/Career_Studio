"""V1.1 版本/对比请求体；全部禁止未知字段。"""
from pydantic import BaseModel, ConfigDict


class VersionCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_version_id: str
