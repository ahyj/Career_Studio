from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base

def now(): return datetime.now(timezone.utc)
class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class User(Base):
    """V1.1 账号；admin 固定 id=local-owner 以承接 MVP 既有数据。"""
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class UserSession(Base):
    """服务端会话；Cookie 只放随机 token，库里只存其 SHA-256。"""
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Notification(Base):
    """V1.1 站内通知：只存摘要，不放业务正文。"""
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    filename: Mapped[str] = mapped_column(String(255)); mime_type: Mapped[str] = mapped_column(String(120)); size: Mapped[int] = mapped_column(Integer); sha256: Mapped[str] = mapped_column(String(64)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # 回收站软删除时间：非空即视为已删除，列表/计数/可用性检查都必须过滤（FUT-06）。
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
class FileText(Base):
    __tablename__ = "file_texts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); text: Mapped[str] = mapped_column(Text); status: Mapped[str] = mapped_column(String(20), default="succeeded"); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); kind: Mapped[str] = mapped_column(String(20), default="native"); warnings: Mapped[list|None] = mapped_column(JSON, nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True); kind: Mapped[str] = mapped_column(String(80)); status: Mapped[str] = mapped_column(String(20), default="queued"); payload: Mapped[dict] = mapped_column(JSON, default=dict); result: Mapped[dict|None] = mapped_column(JSON, nullable=True); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); attempt: Mapped[int] = mapped_column(Integer, default=0); cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False); lease_until: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); retry_of_id: Mapped[str|None] = mapped_column(ForeignKey("tasks.id"), nullable=True); idempotency_key: Mapped[str|None] = mapped_column(String(120), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
class Resume(Base):
    __tablename__ = "resumes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); title: Mapped[str] = mapped_column(String(200)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # 软删除时间；非空表示在回收站，7 天后由 Worker 彻底清理。
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    versions: Mapped[list["ResumeVersion"]] = relationship(cascade="all, delete-orphan", back_populates="resume")
class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (UniqueConstraint("resume_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); number: Mapped[int] = mapped_column(Integer); status: Mapped[str] = mapped_column(String(20), default="draft"); kind: Mapped[str] = mapped_column(String(20), default="master"); title: Mapped[str] = mapped_column(String(200)); revision: Mapped[int] = mapped_column(Integer, default=1); confirmed_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); restored_from_id: Mapped[str|None] = mapped_column(ForeignKey("resume_versions.id"), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now); updated_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True)
    resume: Mapped[Resume] = relationship(foreign_keys=[resume_id], back_populates="versions")
    items: Mapped[list["ResumeItem"]] = relationship(cascade="all, delete-orphan", order_by="ResumeItem.position")
class ResumeItem(Base):
    __tablename__ = "resume_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); item_type: Mapped[str] = mapped_column(String(30)); data: Mapped[dict] = mapped_column(JSON); position: Mapped[int] = mapped_column(Integer, default=0); visible: Mapped[bool] = mapped_column(Boolean, default=True)

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True); title: Mapped[str] = mapped_column(String(200)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # 公司名：岗位级可选信息，旧数据为 NULL；只用于展示，不参与匹配。
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 软删除时间；非空表示在回收站，7 天后由 Worker 彻底清理。
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    versions: Mapped[list["JobVersion"]] = relationship(cascade="all, delete-orphan", back_populates="job")

class JobVersion(Base):
    __tablename__ = "job_versions"
    __table_args__ = (UniqueConstraint("job_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); number: Mapped[int] = mapped_column(Integer); status: Mapped[str] = mapped_column(String(20), default="draft"); title: Mapped[str] = mapped_column(String(200)); jd_text: Mapped[str] = mapped_column(Text, default=""); confirmed_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # JD 截图 data URL：版本级可选信息，只接受 image/jpeg|png|webp；旧数据为 NULL。
    jd_image: Mapped[str | None] = mapped_column(Text, nullable=True)
    job: Mapped[Job] = relationship(back_populates="versions"); requirements: Mapped[list["JobRequirement"]] = relationship(cascade="all, delete-orphan", order_by="JobRequirement.position")

class JobRequirement(Base):
    __tablename__ = "job_requirements"
    __table_args__ = (UniqueConstraint("job_version_id", "position"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); job_version_id: Mapped[str] = mapped_column(ForeignKey("job_versions.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); category: Mapped[str] = mapped_column(String(30)); text: Mapped[str] = mapped_column(Text); weight: Mapped[int] = mapped_column(Integer, default=1); required: Mapped[bool] = mapped_column(Boolean, default=False); source_quote: Mapped[str|None] = mapped_column(Text, nullable=True); source: Mapped[str] = mapped_column(String(20), default="user"); position: Mapped[int] = mapped_column(Integer); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now); updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Match(Base):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True); job_version_id: Mapped[str] = mapped_column(ForeignKey("job_versions.id"), index=True); rule_version: Mapped[str] = mapped_column(String(40)); overall_score: Mapped[float|None] = mapped_column(nullable=True); weighted_coverage: Mapped[float] = mapped_column(default=0); evidence_coverage: Mapped[float] = mapped_column(default=0); required_coverage: Mapped[float] = mapped_column(default=0); hard_status: Mapped[str] = mapped_column(String(20)); confidence: Mapped[float] = mapped_column(default=0); summary: Mapped[dict] = mapped_column(JSON, default=dict); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    items: Mapped[list["MatchItem"]] = relationship(cascade="all, delete-orphan", order_by="MatchItem.created_at")

class MatchItem(Base):
    __tablename__ = "match_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True); requirement_id: Mapped[str] = mapped_column(ForeignKey("job_requirements.id"), index=True); status: Mapped[str] = mapped_column(String(30)); score: Mapped[float|None] = mapped_column(nullable=True); reason: Mapped[str] = mapped_column(Text); evidence: Mapped[list] = mapped_column(JSON, default=list); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AIPreparation(Base):
    __tablename__ = "ai_preparations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); task_type: Mapped[str] = mapped_column(String(40)); scope: Mapped[dict] = mapped_column(JSON); content_hash: Mapped[str] = mapped_column(String(64)); workflow_version: Mapped[str] = mapped_column(String(40)); expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True)); confirmed_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); consumed_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AIRun(Base):
    __tablename__ = "ai_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); preparation_id: Mapped[str] = mapped_column(ForeignKey("ai_preparations.id")); task_id: Mapped[str|None] = mapped_column(ForeignKey("tasks.id"), nullable=True); retry_of_id: Mapped[str|None] = mapped_column(ForeignKey("ai_runs.id"), nullable=True); status: Mapped[str] = mapped_column(String(20), default="queued"); provider: Mapped[str] = mapped_column(String(40), default="dify"); workflow_version: Mapped[str] = mapped_column(String(40)); model: Mapped[str|None] = mapped_column(String(100), nullable=True); prompt_set_version: Mapped[str|None] = mapped_column(String(80), nullable=True); input_hash: Mapped[str|None] = mapped_column(String(64), nullable=True); tokens: Mapped[int|None] = mapped_column(Integer, nullable=True); engine_run_id: Mapped[str|None] = mapped_column(String(120), nullable=True); output_hash: Mapped[str|None] = mapped_column(String(64), nullable=True); questions: Mapped[list] = mapped_column(JSON, default=list); no_suggestion: Mapped[list] = mapped_column(JSON, default=list); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); duration_ms: Mapped[int|None] = mapped_column(Integer, nullable=True); started_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); finished_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AIRunStep(Base):
    """记录 AI 运行步骤元数据，不保存简历或模型正文。"""
    __tablename__ = "ai_run_steps"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); run_id: Mapped[str] = mapped_column(ForeignKey("ai_runs.id"), index=True); step_no: Mapped[int] = mapped_column(Integer, default=1); step: Mapped[str] = mapped_column(String(40)); workflow_version: Mapped[str] = mapped_column(String(40)); status: Mapped[str] = mapped_column(String(20)); input_hash: Mapped[str|None] = mapped_column(String(64), nullable=True); output_hash: Mapped[str|None] = mapped_column(String(64), nullable=True); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); duration_ms: Mapped[int|None] = mapped_column(Integer, nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AISuggestion(Base):
    __tablename__ = "ai_suggestions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); run_id: Mapped[str] = mapped_column(ForeignKey("ai_runs.id"), index=True); item_id: Mapped[str] = mapped_column(String(36)); field: Mapped[str] = mapped_column(String(100), default="text"); requirement_id: Mapped[str|None] = mapped_column(String(36), nullable=True); suggestion_type: Mapped[str] = mapped_column(String(20), default="rewrite"); before_text: Mapped[str] = mapped_column(Text); after_text: Mapped[str] = mapped_column(Text); rationale: Mapped[str] = mapped_column(Text); evidence_ids: Mapped[list] = mapped_column(JSON); risk: Mapped[str] = mapped_column(String(20)); fact_adding: Mapped[bool] = mapped_column(Boolean, default=False); fact_confirmed: Mapped[bool] = mapped_column(Boolean, default=False); audit_status: Mapped[str] = mapped_column(String(20)); audit_report: Mapped[dict] = mapped_column(JSON, default=dict); decision: Mapped[str|None] = mapped_column(String(20), nullable=True); decided_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); edited_text: Mapped[str|None] = mapped_column(Text, nullable=True); applied_version_id: Mapped[str|None] = mapped_column(String(36), nullable=True)


class Template(Base):
    """简历模板（名称/描述）；具体 HTML/CSS 在 TemplateVersion。"""
    __tablename__ = "templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); name: Mapped[str] = mapped_column(String(200)); description: Mapped[str|None] = mapped_column(Text, nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    versions: Mapped[list["TemplateVersion"]] = relationship(cascade="all, delete-orphan", back_populates="template")


class TemplateVersion(Base):
    """模板版本；published=True 才可被文档选择，发布后不可原地修改。"""
    __tablename__ = "template_versions"
    __table_args__ = (UniqueConstraint("template_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); template_id: Mapped[str] = mapped_column(ForeignKey("templates.id"), index=True); number: Mapped[int] = mapped_column(Integer); layout: Mapped[str] = mapped_column(String(20)); html: Mapped[str] = mapped_column(Text); css: Mapped[str] = mapped_column(Text); published: Mapped[bool] = mapped_column(Boolean, default=False); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    template: Mapped[Template] = relationship(back_populates="versions")


class Document(Base):
    """一次 PDF 生成记录：只引用 confirmed 版本/模板版本/文件，不复制简历正文。"""
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True); template_version_id: Mapped[str] = mapped_column(ForeignKey("template_versions.id")); file_id: Mapped[str|None] = mapped_column(ForeignKey("files.id"), nullable=True); status: Mapped[str] = mapped_column(String(20), default="queued"); page_count: Mapped[int|None] = mapped_column(Integer, nullable=True); options: Mapped[dict] = mapped_column(JSON, default=dict); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now); ready_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True)


class Application(Base):
    """投递记录：状态变化只追加事件（docs/02 §5.6）。

    两条创建路径共用一张表：
    - 旧路径：固定引用 job_id + job_version_id + resume_version_id + document_id，
      记录投出时的岗位版本与 PDF；这三列在 0022 起可空，旧值原样保留。
    - 独立记录（2026-11-04）：不依赖岗位/简历，直接写 source/company/JD/附件等
      用户填写的记录内容；job 引用列为 NULL 表示「没有走岗位闭环」。
    JD 文字与图片由 jd_mode 二选一，另一列保持空串，避免同一条记录出现两份互相
    矛盾的 JD。resume_file_id 只指向 files 里的 PDF，不复制文件内容。
    """
    __tablename__ = "applications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True)
    # 旧路径遗留的三列：0022 起可空，旧记录仍指向当时的岗位/简历版本。
    job_id: Mapped[str|None] = mapped_column(ForeignKey("jobs.id"), index=True, nullable=True); job_version_id: Mapped[str|None] = mapped_column(ForeignKey("job_versions.id"), nullable=True); resume_version_id: Mapped[str|None] = mapped_column(ForeignKey("resume_versions.id"), nullable=True); document_id: Mapped[str|None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    # 2026-11-04 新增的记录内容：来源/公司/JD/附件/打招呼语/自我介绍。
    source: Mapped[str|None] = mapped_column(String(120), nullable=True); company: Mapped[str|None] = mapped_column(String(200), nullable=True)
    # jd_mode 取 text / image；默认 text，旧行不迁移也保持一致语义。
    jd_mode: Mapped[str] = mapped_column(String(10), default="text", server_default="text"); jd_text: Mapped[str] = mapped_column(Text, default="", server_default=""); jd_image: Mapped[str] = mapped_column(Text, default="", server_default="")
    # 简历附件（仅 PDF）：外键指向 files.id，文件删除后附件链接应视为失效，由接口兜底。
    resume_file_id: Mapped[str|None] = mapped_column(ForeignKey("files.id"), nullable=True); greeting: Mapped[str] = mapped_column(Text, default="", server_default=""); intro: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="pending"); applied_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); channel: Mapped[str|None] = mapped_column(String(120), nullable=True); notes: Mapped[str|None] = mapped_column(Text, nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now); updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    events: Mapped[list["ApplicationEvent"]] = relationship(cascade="all, delete-orphan", order_by="ApplicationEvent.created_at")


class ApplicationEvent(Base):
    """投递状态事件；追加式，不更新/删除历史。"""
    __tablename__ = "application_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); from_status: Mapped[str|None] = mapped_column(String(20), nullable=True); to_status: Mapped[str] = mapped_column(String(20)); note: Mapped[str|None] = mapped_column(Text, nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CoverLetter(Base):
    """求职信草稿（V1.5 FUT-11）：绑定一条投递及其岗位/简历版本。

    paragraphs 逐段保存来源 ID，便于前端标注“这句来自哪条经历/要求”；
    content 是用户可整体编辑的全文，两者分开保存，允许只改全文不重排段落。
    只允许 draft 编辑；本轮不做确认/导出，避免提前实现未批准范围。
    """
    __tablename__ = "cover_letters"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    job_version_id: Mapped[str] = mapped_column(ForeignKey("job_versions.id"))
    resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"))
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    paragraphs: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class InterviewPrep(Base):
    """面试准备草稿（V1.5 FUT-12）：绑定一条投递及其岗位/简历版本。

    questions 每项保存问题、证据 ID、STAR 提纲与 need_fact 标记；证据 ID 只指向
    该投递固定版本的 resume_items/job_requirements，不复制正文。weaknesses 只记录
    需补事实的缺口，不预测面试结果。只允许 draft 编辑，本轮不做确认/导出。
    """
    __tablename__ = "interview_preps"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    job_version_id: Mapped[str] = mapped_column(ForeignKey("job_versions.id"))
    resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    questions: Mapped[list] = mapped_column(JSON, default=list)
    weaknesses: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditEvent(Base):
    """账号级审计事件（导出/注销）。

    owner_id 可空：注销后账号已不存在，但审计事件必须保留；此时用 subject_id
    记住“事件属于哪个账号”，owner_id 置空，避免外键指向已删除用户。
    metadata 只存计数/格式等摘要，绝不存简历/JD 正文、密码或密钥。
    """
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 事件主体：注销后仍能按 subject_id 追溯；与 owner_id 分开，便于账号删除后保留。
    subject_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 属性名用 meta：SQLAlchemy 声明式的 metadata 是保留名，这里显式映射到 metadata 列。
    meta: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
