"""V1.1 回收站软删除（FUT-06）。

只给 resumes/jobs/files 加可空 deleted_at：非空表示进入回收站，
7 天内可恢复，过期由 Worker 彻底清理。历史行 deleted_at 为空，语义不变。
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"

_TABLES = ("resumes", "jobs", "files")


def upgrade():
    for table in _TABLES:
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    # SQLite 不支持 DROP COLUMN，用 batch 模式重建表，保证降级在 SQLite/PG 都可用。
    for table in _TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_column("deleted_at")
