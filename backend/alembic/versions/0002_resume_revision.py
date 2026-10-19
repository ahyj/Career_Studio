from alembic import op
import sqlalchemy as sa
revision="0002"; down_revision="0001"
def upgrade(): op.add_column("resume_versions", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
def downgrade(): op.drop_column("resume_versions", "revision")
