"""简历版本增加 updated_at：供「我的简历」列表显示最后一次修改时间。

为什么加这一列：列表页要显示“最后一次修改”，而 created_at 只在建版本时写一次，
编辑草稿不会变；用 created_at 代替会把“刚改过”显示成旧日期，误导用户。
为什么放版本级而不是简历级：一个简历有多个版本（草稿/确认/恢复），列表时间取最新
版本的修改时间即可；以后要看单版本历史时也不用再加列。

旧数据如何处理：列保持 NULL，升级时用 created_at 回填一次，保证旧简历不在列表里
显示“未知时间”；回填只写时间，不改任何正文或状态。

为什么用 batch_alter_table：SQLite 不支持 DROP COLUMN；batch 模式在 SQLite 走整表
重建、在 PostgreSQL 等价普通 ALTER，upgrade/downgrade 都可往返。
"""
import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade():
    with op.batch_alter_table("resume_versions") as batch:
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    # 旧行没有修改时间：用建版本时间兜底，列表不会出现空白时间。
    op.execute("UPDATE resume_versions SET updated_at = created_at WHERE updated_at IS NULL")


def downgrade():
    with op.batch_alter_table("resume_versions") as batch:
        batch.drop_column("updated_at")
