from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from .common import ItemIn

class ResumeCreate(BaseModel): title: str

class ResumeRename(BaseModel):
    """重命名只改简历显示名，不动版本正文与状态。"""
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)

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

class PreviewRenderIn(BaseModel):
    """POST /resume-versions/{vid}/preview-html 的请求体（契约 §3）。

    为什么用请求体条目而不是先保存：编辑器实时预览发生在 900ms 保存防抖之前，
    若先 PUT 再渲染，每次输入都会写库、涨 revision，还可能把半成品条目留在
    版本历史里；items 只作为本次投影的输入，不落库。
    template_version_id 缺省时用第一条已发布模板；options 与 /preview 同源。
    """
    model_config = ConfigDict(extra="forbid")
    template_version_id: str | None = None
    options: dict = Field(default_factory=dict)
    # 1–200 条：空列表没有可渲染内容；上限防止超大请求拖垮渲染线程。
    items: list[ItemIn] = Field(min_length=1, max_length=200)

class VersionOut(BaseModel):
    """版本对外结构；revision 必须返回，客户端下次保存时原样带回。

    created_at/updated_at 供「我的简历」列表显示最后修改时间；旧数据 updated_at 为空时
    前端回落到 created_at，所以这里允许 None。
    """
    model_config = ConfigDict(from_attributes=True); id: str; number: int; status: str; kind: str; title: str; revision: int; created_at: datetime; updated_at: datetime | None = None; items: list[ItemOut]

class ResumeOut(BaseModel): model_config = ConfigDict(from_attributes=True); id: str; title: str; versions: list[VersionOut]
