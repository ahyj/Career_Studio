from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"

# Step 3 新增版本化岗位要求与追加式匹配报告。
def upgrade():
    op.create_table("jobs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("title", sa.String(200)), sa.Column("created_at", sa.DateTime(timezone=True)))
    op.create_table("job_versions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), index=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("number", sa.Integer), sa.Column("status", sa.String(20)), sa.Column("title", sa.String(200)), sa.Column("jd_text", sa.Text), sa.Column("confirmed_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("job_id", "number"))
    op.create_table("job_requirements", sa.Column("id", sa.String(36), primary_key=True), sa.Column("job_version_id", sa.String(36), sa.ForeignKey("job_versions.id"), index=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("category", sa.String(30)), sa.Column("text", sa.Text), sa.Column("weight", sa.Integer), sa.Column("required", sa.Boolean), sa.Column("source_quote", sa.Text), sa.Column("source", sa.String(20)), sa.Column("position", sa.Integer), sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True)), sa.UniqueConstraint("job_version_id", "position"))
    op.create_table("matches", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(64), index=True), sa.Column("resume_version_id", sa.String(36), sa.ForeignKey("resume_versions.id"), index=True), sa.Column("job_version_id", sa.String(36), sa.ForeignKey("job_versions.id"), index=True), sa.Column("rule_version", sa.String(40)), sa.Column("overall_score", sa.Float), sa.Column("weighted_coverage", sa.Float), sa.Column("evidence_coverage", sa.Float), sa.Column("required_coverage", sa.Float), sa.Column("hard_status", sa.String(20)), sa.Column("confidence", sa.Float), sa.Column("summary", sa.JSON), sa.Column("created_at", sa.DateTime(timezone=True)))
    op.create_table("match_items", sa.Column("id", sa.String(36), primary_key=True), sa.Column("match_id", sa.String(36), sa.ForeignKey("matches.id"), index=True), sa.Column("requirement_id", sa.String(36), sa.ForeignKey("job_requirements.id"), index=True), sa.Column("status", sa.String(30)), sa.Column("score", sa.Float), sa.Column("reason", sa.Text), sa.Column("evidence", sa.JSON), sa.Column("created_at", sa.DateTime(timezone=True)))

def downgrade():
    for name in ("match_items", "matches", "job_requirements", "job_versions", "jobs"):
        op.drop_table(name)
