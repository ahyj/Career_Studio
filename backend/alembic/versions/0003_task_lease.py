from alembic import op
import sqlalchemy as sa
revision="0003"; down_revision="0002"
def upgrade(): op.add_column("tasks", sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True))
def downgrade(): op.drop_column("tasks", "lease_until")
