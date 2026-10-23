"""补充 Step 4 运行取消、重试、幂等和审计元数据字段。"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"


def upgrade():
    """只增加可空字段和步骤序号，保留已有 AI 运行记录。"""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    additions = {
        "tasks": [("retry_of_id", sa.String(36), None), ("idempotency_key", sa.String(120), None)],
        "ai_preparations": [("consumed_at", sa.DateTime(timezone=True), None)],
        "ai_runs": [("task_id", sa.String(36), None), ("retry_of_id", sa.String(36), None), ("provider", sa.String(40), None), ("output_hash", sa.String(64), None), ("questions", sa.JSON, None), ("no_suggestion", sa.JSON, None), ("started_at", sa.DateTime(timezone=True), None), ("finished_at", sa.DateTime(timezone=True), None)],
        "ai_run_steps": [("step_no", sa.Integer, None)],
        "ai_suggestions": [("field", sa.String(100), None), ("requirement_id", sa.String(36), None), ("suggestion_type", sa.String(20), None), ("audit_report", sa.JSON, None), ("fact_confirmed", sa.Boolean, None)],
    }
    defaults = {"provider": "dify", "questions": "[]", "no_suggestion": "[]", "step_no": "1", "field": "text", "suggestion_type": "rewrite", "audit_report": "{}", "fact_confirmed": "0"}
    for table, columns in additions.items():
        existing = {column["name"] for column in inspector.get_columns(table)}
        missing = [item for item in columns if item[0] not in existing]
        if missing:
            with op.batch_alter_table(table) as batch:
                for name, column_type, foreign_key in missing:
                    kwargs = {"nullable": False if name in defaults else True}
                    if name in defaults:
                        kwargs["server_default"] = defaults[name]
                    batch.add_column(sa.Column(name, column_type, *([foreign_key] if foreign_key is not None else []), **kwargs))


def downgrade():
    """回滚本次增加的元数据字段，不删除 AI 正文记录。"""
    for table, column in (
        ("ai_suggestions", "fact_confirmed"), ("ai_suggestions", "audit_report"), ("ai_suggestions", "suggestion_type"),
        ("ai_suggestions", "requirement_id"), ("ai_suggestions", "field"),
        ("ai_run_steps", "step_no"), ("ai_runs", "finished_at"),
        ("ai_runs", "started_at"), ("ai_runs", "no_suggestion"), ("ai_runs", "questions"), ("ai_runs", "output_hash"),
        ("ai_runs", "provider"), ("ai_runs", "retry_of_id"),
        ("ai_runs", "task_id"), ("ai_preparations", "consumed_at"),
        ("tasks", "idempotency_key"), ("tasks", "retry_of_id"),
    ):
        op.drop_column(table, column)
