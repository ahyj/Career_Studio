"""求职信（V1.5 FUT-11）：基于 confirmed 版本起草、逐段标注来源。

为什么独立建表而不是复用 documents：求职信是“可编辑的草稿 + 逐段来源”，
documents 记录的是不可变的 PDF 产物；两者生命周期和编辑语义都不同。
为什么同时存 application_id/job_version_id/resume_version_id：application 是
归属与版本校验的入口，两个 version_id 冗余保存后，读取/编辑段落来源时不必
再沿投递反查，也不会因投递字段异常而失去追溯依据。
paragraphs 用 JSON 保存 [{text, source_item_ids, source_requirement_ids}]，
只引用真实条目/要求 ID，不复制正文到别的表。
"""
import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    """创建 cover_letters；owner/application 建索引，支撑按账号与投递检索。"""
    op.create_table(
        "cover_letters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("job_version_id", sa.String(36), sa.ForeignKey("job_versions.id"), nullable=False),
        sa.Column("resume_version_id", sa.String(36), sa.ForeignKey("resume_versions.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("paragraphs", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cover_letters_owner_id", "cover_letters", ["owner_id"])
    op.create_index("ix_cover_letters_application_id", "cover_letters", ["application_id"])


def downgrade():
    """回滚只删求职信表；它不承载投递/版本本身，删表不影响投递历史。"""
    op.drop_index("ix_cover_letters_application_id", table_name="cover_letters")
    op.drop_index("ix_cover_letters_owner_id", table_name="cover_letters")
    op.drop_table("cover_letters")
