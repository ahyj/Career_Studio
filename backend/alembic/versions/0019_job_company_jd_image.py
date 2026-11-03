"""岗位公司名 + 岗位版本 JD 图片（data URL）两列。

为什么加：岗位页要在列表/报告里显示公司名，并允许用户上传 JD 截图而不是只粘贴文字
（用户 2026-11-03 明确同意这两列的最小后端改动）。两列都是可选补充信息，
不参与匹配分数/覆盖率/证据计算，也不改状态机。

旧数据如何处理：两列都保持 NULL，表示“用户未填写”，API 序列化为空串，不做事后回填；
加的是可空列，旧行语义不变，也不需要停 Worker 或清任务租约。

为什么用 batch_alter_table：SQLite 不支持 DROP COLUMN，batch 模式在 SQLite 走整表重建、
在 PostgreSQL 等价普通 ALTER，保证 upgrade/downgrade 往返都可用。
"""
import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    # company 放 Job 级：同一岗位的多个版本共用一个公司名。
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("company", sa.String(200), nullable=True))
    # jd_image 放版本级：历史版本保留当时的 JD 截图，新建版本不会改写旧图。
    with op.batch_alter_table("job_versions") as batch:
        batch.add_column(sa.Column("jd_image", sa.Text(), nullable=True))


def downgrade():
    # 先删版本级再删岗位级，与 upgrade 顺序相反；新列无下游依赖，回滚只丢本轮用户填写的图片/公司名。
    with op.batch_alter_table("job_versions") as batch:
        batch.drop_column("jd_image")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("company")
