"""投递 API 的请求/响应模型；状态枚举与 docs/02 §5.6 对齐。

2026-11-04 用户要求投递跟踪直接记录「来源 / 公司名 / 岗位 JD / 简历附件 / 打招呼语 /
自我介绍 / 投递情况」，因此 CreateIn 不再强制岗位版本与简历版本；旧字段全部保留为
可选兼容字段，旧客户端（含既有测试与 e2e 脚本）仍能按原样创建投递。
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 2026-11-04 用户指定投递情况：已投递 / 面试（一面、二面、三面）/ 笔试 / Offer（已同意、已拒绝）。
# 旧状态仍保留在枚举里，保证老记录能被序列化与旧客户端读取；新 UI 只展示新选项。
ApplicationStatus = Literal[
    "applied", "interview_1", "interview_2", "interview_3", "assessment",
    "offer_accepted", "offer_declined",
    # 旧状态（兼容历史记录）
    "pending", "screening", "interview", "offer", "rejected", "withdrawn",
]

# 图片模式的 JD 只接受浏览器 canvas 压缩后的 data URL；与 services.matching 的前缀一致。
# 这里只做前缀粗校验（422 尽早拦下），严格校验与落库清洗在 services.applications。
JD_IMAGE_PREFIX = "data:image/"


class ApplicationCreateIn(BaseModel):
    """创建投递。

    - 独立记录：source/company 至少填一个，JD 文字或图片按 jd_mode 二选一；
    - 旧路径：传 job_version_id + resume_version_id（可选 document_id）时，JD 与
      简历 PDF 由岗位/简历版本提供，新字段可以为空。
    """
    model_config = ConfigDict(extra="forbid")

    # —— 记录内容（2026-11-04 新增）——
    source: str | None = Field(default=None, max_length=120)
    company: str | None = Field(default=None, max_length=200)
    jd_mode: Literal["text", "image"] = "text"
    # 上限与岗位 JD 对齐：文字 20 万字符、图片 data URL 1.2MB（前端压缩到 ≤800KB）。
    jd_text: str = Field(default="", max_length=200_000)
    jd_image: str = Field(default="", max_length=1_200_000)
    resume_file_id: str | None = Field(default=None, max_length=36)
    greeting: str = Field(default="", max_length=4_000)
    intro: str = Field(default="", max_length=8_000)
    status: ApplicationStatus = "pending"
    applied_at: datetime | None = None

    # —— 旧路径兼容字段：全部可选，旧客户端还能按原契约创建 ——
    job_version_id: str | None = Field(default=None, max_length=36)
    resume_version_id: str | None = Field(default=None, max_length=36)
    document_id: str | None = Field(default=None, max_length=36)
    channel: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _check_jd_mode(self):
        """JD 二选一：图片模式必须带图片 data URL；文字模式忽略误传的图片。

        旧路径（job_version_id）的 JD 存在岗位版本上，不参与校验；文字模式不强制
        填写，允许先记下来源与公司名、稍后补充 JD。
        """
        if self.job_version_id or self.jd_mode != "image":
            return self
        if not self.jd_image:
            raise ValueError("jd_image_required")
        if not self.jd_image.startswith(JD_IMAGE_PREFIX):
            raise ValueError("invalid_jd_image")
        return self


class ApplicationStatusIn(BaseModel):
    """只允许改状态并追加一条备注；历史事件不可编辑。"""
    model_config = ConfigDict(extra="forbid")
    status: ApplicationStatus
    note: str | None = Field(default=None, max_length=1000)


class ApplicationNotesIn(BaseModel):
    """编辑投递备注；传空串表示清空。"""
    model_config = ConfigDict(extra="forbid")
    notes: str | None = Field(default=None, max_length=2000)


class ApplicationEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    from_status: str | None = None
    to_status: str
    note: str | None = None
    created_at: datetime


class ApplicationOut(BaseModel):
    """投递输出：新记录字段在前，旧 job/resume 引用改为可空（独立记录时为 None）。"""
    model_config = ConfigDict(from_attributes=True)
    id: str
    source: str | None = None
    company: str | None = None
    jd_mode: str = "text"
    jd_text: str = ""
    jd_image: str = ""
    resume_file_id: str | None = None
    greeting: str = ""
    intro: str = ""
    status: str
    applied_at: datetime | None = None
    channel: str | None = None
    notes: str | None = None
    # 旧记录仍带这三列；独立创建时为 None，前端只做兜底展示。
    job_id: str | None = None
    job_version_id: str | None = None
    resume_version_id: str | None = None
    document_id: str | None = None
    created_at: datetime
    updated_at: datetime
    events: list[ApplicationEventOut] = Field(default_factory=list)
