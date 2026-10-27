"""面试准备（V1.5 FUT-12）：基于 confirmed 版本生成问题/STAR 提纲/需补事实。

为什么独立建表：面试准备是可编辑的草稿，生命周期跟随一条投递，既不是 PDF 产物
（documents），也不是求职信（cover_letters），混用会破坏各自的编辑语义。
为什么同时存 application_id/job_version_id/resume_version_id：application 是归属
与版本校验入口，冗余版本 ID 让读取/编辑证据时不必沿投递反查；三列都设外键，
账号注销时按 applications → interview_preps 的顺序清理，不留下孤儿行。
questions 用 JSON 保存 [{question, evidence_ids, star{situation,task,action,result},
need_fact}]；evidence_ids 只存真实 resume_items/job_requirements 主键，不复制正文。
weaknesses 用 JSON 字符串列表，只记录“需补事实”的缺口，不预测面试结果。
"""
import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    """创建 interview_preps；owner/application 建索引，支撑按账号与投递检索。"""
    op.create_table(
        "interview_preps",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("job_version_id", sa.String(36), sa.ForeignKey("job_versions.id"), nullable=False),
        sa.Column("resume_version_id", sa.String(36), sa.ForeignKey("resume_versions.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("weaknesses", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_interview_preps_owner_id", "interview_preps", ["owner_id"])
    op.create_index("ix_interview_preps_application_id", "interview_preps", ["application_id"])


def downgrade():
    """回滚只删面试准备表；它不承载投递/版本本身，删表不影响投递历史。"""
    op.drop_index("ix_interview_preps_application_id", table_name="interview_preps")
    op.drop_index("ix_interview_preps_owner_id", table_name="interview_preps")
    op.drop_table("interview_preps")
