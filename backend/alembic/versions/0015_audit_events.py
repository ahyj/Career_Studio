"""账号审计事件（FUT-07）：导出/注销留痕。

为什么新增迁移而不是复用 tasks/notifications：审计事件是账号生命周期记录，
注销后账号数据全部删除，但事件必须保留；owner_id 因此可空，用 subject_id
保留主体，metadata 只存计数/格式摘要，不存正文或密钥。

为什么 0015 而不是 0016：当前迁移链 head 是 0014，0015 未被占用，按“顺延”规则
取下一个连续编号，避免在迁移历史里留空洞。
"""
import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    """创建 audit_events；owner/action/created 建索引，支撑按账号与时间检索。"""
    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=True),
        sa.Column("subject_id", sa.String(64), nullable=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_owner_id", "audit_events", ["owner_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade():
    """回滚只删事件表；审计事件不是业务数据，删表不影响账号/简历/岗位。"""
    op.drop_index("ix_audit_events_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_action", table_name="audit_events")
    op.drop_index("ix_audit_events_owner_id", table_name="audit_events")
    op.drop_table("audit_events")
