from alembic import op
revision="0001"; down_revision=None
def upgrade():
    from app.db.session import Base
    import app.models
    Base.metadata.create_all(op.get_bind())
def downgrade():
    from app.db.session import Base
    import app.models
    Base.metadata.drop_all(op.get_bind())
