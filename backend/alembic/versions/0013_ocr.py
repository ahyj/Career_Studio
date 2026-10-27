"""V1.1 OCR：file_texts 记录来源类型与低置信度警告。

native = PDF/DOCX/MD 原生文本；ocr = 图片/扫描件识别。warnings 只存
低置信度行/页摘要，不放整页图片或密钥。
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    with op.batch_alter_table("file_texts") as batch:
        batch.add_column(sa.Column("kind", sa.String(20), nullable=False, server_default="native"))
        batch.add_column(sa.Column("warnings", sa.JSON(), nullable=True))
    op.create_index("ix_file_texts_kind", "file_texts", ["kind"])


def downgrade():
    op.drop_index("ix_file_texts_kind", table_name="file_texts")
    with op.batch_alter_table("file_texts") as batch:
        batch.drop_column("warnings")
        batch.drop_column("kind")
