from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from .common import ItemIn

class ResumeCreate(BaseModel): title: str

class ItemsUpdateIn(BaseModel):
    """PUT /resume-versions/{vid}/items 的请求体。

    revision 是客户端读到的版本号，用于乐观锁：客户端必须回传它，服务端据此判断
    本次编辑是否基于最新快照，避免旧标签页静默覆盖他人已保存的条目。
    items 是整份条目快照（整体替换），不是增量补丁：这样保存结果只取决于请求本身，
    不会把“未提交的旧条目”与“新条目”混合成半新半旧的状态。
    extra="forbid"：契约外的字段直接 422，防止前端字段改名后静默丢数据。
    """
    model_config = ConfigDict(extra="forbid")
    # revision 从 1 开始；0/负数一定是客户端 bug，直接 422，不用等到 409。
    revision: int = Field(ge=1)
    items: list[ItemIn]

class ItemOut(ItemIn): id: str

class VersionOut(BaseModel):
    """版本对外结构；revision 必须返回，客户端下次保存时原样带回。"""
    model_config = ConfigDict(from_attributes=True); id: str; number: int; status: str; kind: str; title: str; revision: int; items: list[ItemOut]

class ResumeOut(BaseModel): model_config = ConfigDict(from_attributes=True); id: str; title: str; versions: list[VersionOut]
