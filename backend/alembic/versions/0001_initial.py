"""P1-1 收口：把 0001 重建为显式建表的 Step 1/2 迁移基线。

为什么不再用 Base.metadata.create_all：
- create_all 按“当前全部模型”建库，空库升级时会提前建出后续迁移才负责的表/列
  （如 resume_versions.revision、jobs、ai_*），0002 再 add_column 就会重复失败；
- 迁移脚本应描述“当时应有的 schema”，不能随模型漂移，否则历史库无法复现。

为什么只建 7 张表、不建后续字段：
- Step 1 建 workspaces/files/file_texts/tasks，Step 2 建 resumes/resume_versions/resume_items；
- resume_versions.revision 由 0002 追加，tasks.lease_until 由 0003 追加，
  tasks.retry_of_id/idempotency_key 由 0006 追加，这些列不能提前写进基线；
- jobs/matches（0004）与 ai_*（0005）同理由各自迁移负责。

本文件是预发布期基线重写（2026-10-23 用户批准）：已有开发库不删除、不 downgrade，
只保证“空库 0001→head”与“head→base→head”可复现。
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


# 建表顺序按外键依赖：被引用的父表先建；downgrade 逆序删除（子表先）。
def upgrade():
    # Step 1：文件与任务地基。字段与当时模型一致，后续迁移只做追加。
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_workspaces_owner_id", "workspaces", ["owner_id"])

    op.create_table(
        "files",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        # 唯一约束只保证“同一存储键一条元数据”；内容去重需另做 sha256 查询/唯一约束。
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_files_owner_id", "files", ["owner_id"])

    op.create_table(
        "file_texts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("file_id", sa.String(36), sa.ForeignKey("files.id"), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        # status 用 text + 应用层校验（07 §4.1：不用数据库枚举）。
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_file_texts_file_id", "file_texts", ["file_id"])
    op.create_index("ix_file_texts_owner_id", "file_texts", ["owner_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tasks_owner_id", "tasks", ["owner_id"])

    # Step 2：简历与不可变版本。restored_from_id 自引用在此按基线创建；revision 由 0002 追加。
    op.create_table(
        "resumes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_resumes_owner_id", "resumes", ["owner_id"])

    op.create_table(
        "resume_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("resume_id", sa.String(36), sa.ForeignKey("resumes.id"), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        # 可空表示允许“无来源”；删除策略由应用层处理（当前没有 ON DELETE）。
        sa.Column("restored_from_id", sa.String(36), sa.ForeignKey("resume_versions.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("resume_id", "number"),
    )
    op.create_index("ix_resume_versions_resume_id", "resume_versions", ["resume_id"])
    op.create_index("ix_resume_versions_owner_id", "resume_versions", ["owner_id"])

    op.create_table(
        "resume_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("resume_versions.id"), nullable=False),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("item_type", sa.String(30), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("visible", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_resume_items_version_id", "resume_items", ["version_id"])
    op.create_index("ix_resume_items_owner_id", "resume_items", ["owner_id"])


def downgrade():
    # 逆序删除，保证 SQLite 打开外键时也不会因子表仍在而失败。
    op.drop_table("resume_items")
    op.drop_table("resume_versions")
    op.drop_table("resumes")
    op.drop_table("tasks")
    op.drop_table("file_texts")
    op.drop_table("files")
    op.drop_table("workspaces")
