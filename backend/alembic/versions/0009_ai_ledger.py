"""AI 账本字段（AI03）：模型、prompt 版本、输入哈希、token、Dify 运行 ID、决定时间。

只加可空列，保留历史运行；老数据不会因缺字段而失败。docs/03 §9 账本要求
“可复盘一次运行用了什么模型/prompt、输入指纹、耗时与决定时间”。
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    with op.batch_alter_table("ai_runs") as batch:
        batch.add_column(sa.Column("model", sa.String(100), nullable=True))
        batch.add_column(sa.Column("prompt_set_version", sa.String(80), nullable=True))
        batch.add_column(sa.Column("input_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("tokens", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("engine_run_id", sa.String(120), nullable=True))
    with op.batch_alter_table("ai_suggestions") as batch:
        batch.add_column(sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("ai_suggestions") as batch:
        batch.drop_column("decided_at")
    with op.batch_alter_table("ai_runs") as batch:
        batch.drop_column("engine_run_id")
        batch.drop_column("tokens")
        batch.drop_column("input_hash")
        batch.drop_column("prompt_set_version")
        batch.drop_column("model")
