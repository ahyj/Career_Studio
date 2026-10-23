from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"

# Step 4 保存不可变 A0 快照、运行账本和逐条建议决定。
def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "ai_preparations" not in tables:
        op.create_table("ai_preparations", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("task_type", sa.String(40)), sa.Column("scope", sa.JSON), sa.Column("content_hash", sa.String(64)), sa.Column("workflow_version", sa.String(40)), sa.Column("expires_at", sa.DateTime(timezone=True)), sa.Column("confirmed_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True)))
    if "ai_runs" not in tables:
        op.create_table("ai_runs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("preparation_id", sa.String(36), sa.ForeignKey("ai_preparations.id")), sa.Column("status", sa.String(20)), sa.Column("workflow_version", sa.String(40)), sa.Column("error_code", sa.String(80)), sa.Column("duration_ms", sa.Integer), sa.Column("created_at", sa.DateTime(timezone=True)))
    if "ai_run_steps" not in tables:
        op.create_table("ai_run_steps", sa.Column("id", sa.String(36), primary_key=True), sa.Column("run_id", sa.String(36), sa.ForeignKey("ai_runs.id"), index=True), sa.Column("step", sa.String(40)), sa.Column("workflow_version", sa.String(40)), sa.Column("status", sa.String(20)), sa.Column("input_hash", sa.String(64)), sa.Column("output_hash", sa.String(64)), sa.Column("error_code", sa.String(80)), sa.Column("duration_ms", sa.Integer), sa.Column("created_at", sa.DateTime(timezone=True)))
    if "ai_suggestions" not in tables:
        op.create_table("ai_suggestions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("run_id", sa.String(36), sa.ForeignKey("ai_runs.id"), index=True), sa.Column("item_id", sa.String(36)), sa.Column("before_text", sa.Text), sa.Column("after_text", sa.Text), sa.Column("rationale", sa.Text), sa.Column("evidence_ids", sa.JSON), sa.Column("risk", sa.String(20)), sa.Column("fact_adding", sa.Boolean), sa.Column("audit_status", sa.String(20)), sa.Column("decision", sa.String(20)), sa.Column("edited_text", sa.Text), sa.Column("applied_version_id", sa.String(36)))

def downgrade():
    op.drop_table("ai_suggestions"); op.drop_table("ai_run_steps"); op.drop_table("ai_runs"); op.drop_table("ai_preparations")
