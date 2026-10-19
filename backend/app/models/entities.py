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
class File(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    filename: Mapped[str] = mapped_column(String(255)); mime_type: Mapped[str] = mapped_column(String(120)); size: Mapped[int] = mapped_column(Integer); sha256: Mapped[str] = mapped_column(String(64)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
class FileText(Base):
    __tablename__ = "file_texts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); text: Mapped[str] = mapped_column(Text); status: Mapped[str] = mapped_column(String(20), default="succeeded"); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(64), index=True); kind: Mapped[str] = mapped_column(String(80)); status: Mapped[str] = mapped_column(String(20), default="queued"); payload: Mapped[dict] = mapped_column(JSON, default=dict); result: Mapped[dict|None] = mapped_column(JSON, nullable=True); error_code: Mapped[str|None] = mapped_column(String(80), nullable=True); attempt: Mapped[int] = mapped_column(Integer, default=0); cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False); lease_until: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
class Resume(Base):
    __tablename__ = "resumes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); owner_id: Mapped[str] = mapped_column(String(64), index=True); title: Mapped[str] = mapped_column(String(200)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    versions: Mapped[list["ResumeVersion"]] = relationship(cascade="all, delete-orphan", back_populates="resume")
class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (UniqueConstraint("resume_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); number: Mapped[int] = mapped_column(Integer); status: Mapped[str] = mapped_column(String(20), default="draft"); kind: Mapped[str] = mapped_column(String(20), default="master"); title: Mapped[str] = mapped_column(String(200)); revision: Mapped[int] = mapped_column(Integer, default=1); confirmed_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True), nullable=True); restored_from_id: Mapped[str|None] = mapped_column(ForeignKey("resume_versions.id"), nullable=True); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resume: Mapped[Resume] = relationship(foreign_keys=[resume_id], back_populates="versions")
    items: Mapped[list["ResumeItem"]] = relationship(cascade="all, delete-orphan", order_by="ResumeItem.position")
class ResumeItem(Base):
    __tablename__ = "resume_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4())); version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True); owner_id: Mapped[str] = mapped_column(String(64), index=True); item_type: Mapped[str] = mapped_column(String(30)); data: Mapped[dict] = mapped_column(JSON); position: Mapped[int] = mapped_column(Integer, default=0); visible: Mapped[bool] = mapped_column(Boolean, default=True)
