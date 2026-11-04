"""投递记录改为可独立创建，并补齐用户 2026-11-04 要求的记录字段。

为什么加这些列：用户要求投递跟踪直接记录「来源 / 公司名 / 岗位 JD（文字或图片）/
简历附件 / 打招呼语 / 自我介绍 / 投递情况」，不再强制先建岗位、跑匹配、生成 PDF。
原来 applications 必须引用 job_id + job_version_id + resume_version_id，创建接口也
只收这三个 ID，导致记一条投递前必须先走完岗位与简历闭环。

为什么旧列只放开可空、不删除：旧记录仍然固定引用投递当时的岗位/简历/PDF，删列会
丢历史；这里只去掉 NOT NULL，旧行原值一行不动，新行留 NULL 表示「独立记录」。
document_id 在 0008 里已经是可空，本次不重复处理。

为什么用 batch_alter_table：SQLite 不支持 ALTER COLUMN / DROP COLUMN，batch 模式在
SQLite 走整表重建、在 PostgreSQL 等价普通 ALTER，保证 upgrade → downgrade → upgrade
往返都可用（与 0019/0020 同一写法）。整表重建会按反射结果复制旧数据与既有索引/外键；
迁移用的是 alembic 自己的引擎，没有开 PRAGMA foreign_keys，重建不会被
application_events / cover_letters / interview_preps 的子表外键挡住。

downgrade 的保守取舍：只删本轮新增的列，不把 job_id / job_version_id /
resume_version_id 改回 NOT NULL——独立创建的记录这三列本来就是 NULL，改回非空会
直接失败；在 SQLite 上还可能把 NULL 回填进旧行，等于毁数据。要真正回到旧结构得先
清理这些记录，那是独立的数据迁移，不放在 schema 回滚里做（回滚不应悄悄删用户数据）。
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"

# 批处理重建表时必须给约束起名：SQLite 建表时外键是匿名的，反射回来没有名字，
# Alembic 会报 “Constraint must have a name”。这里用固定命名约定，重建出的表结构
# 与原来等价（列/索引/外键都不变，只是约束有了可引用的名字）。
_NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# 新列清单集中定义：upgrade 加、downgrade 按相反顺序删，避免两处写漏。
_NEW_COLUMNS = [
    # 来源：招聘平台/内推/官网等，用户可自定义，旧数据为 NULL。
    sa.Column("source", sa.String(120), nullable=True),
    # 公司名：与岗位表解耦，独立记录时也能直接写公司。
    sa.Column("company", sa.String(200), nullable=True),
    # JD 模式：text / image，二选一；默认 text，保证旧行语义不变。
    sa.Column("jd_mode", sa.String(10), nullable=False, server_default="text"),
    # JD 文字与图片各自一列：图片只存用户上传压缩后的 data URL。
    sa.Column("jd_text", sa.Text(), nullable=False, server_default=""),
    sa.Column("jd_image", sa.Text(), nullable=False, server_default=""),
    # 简历附件：指向 files.id（只接受 PDF），不复制文件内容，删除走回收站。
    # 外键必须显式命名：batch 模式会把新列上的外键当独立 add_constraint 处理，
    # 匿名约束会直接报 “Constraint must have a name”。
    sa.Column("resume_file_id", sa.String(36), sa.ForeignKey("files.id", name="fk_applications_resume_file_id_files"), nullable=True),
    sa.Column("greeting", sa.Text(), nullable=False, server_default=""),
    sa.Column("intro", sa.Text(), nullable=False, server_default=""),
]


def upgrade():
    """一次 batch 完成「加新列 + 旧引用列放开 NOT NULL」，只重建一次表。"""
    with op.batch_alter_table("applications", naming_convention=_NAMING_CONVENTION) as batch:
        for column in _NEW_COLUMNS:
            batch.add_column(column)
        # 旧记录保留原值，只是允许新记录不带岗位/简历/PDF。
        batch.alter_column("job_id", existing_type=sa.String(36), existing_nullable=False, nullable=True)
        batch.alter_column("job_version_id", existing_type=sa.String(36), existing_nullable=False, nullable=True)
        batch.alter_column("resume_version_id", existing_type=sa.String(36), existing_nullable=False, nullable=True)


def downgrade():
    """只回滚本轮新增列；旧引用列的可空性按上面的取舍保持不变。"""
    with op.batch_alter_table("applications", naming_convention=_NAMING_CONVENTION) as batch:
        # 逆序删除，先删带外键的列再删普通列，读起来与 upgrade 对称。
        for column in reversed(_NEW_COLUMNS):
            batch.drop_column(column.name)
