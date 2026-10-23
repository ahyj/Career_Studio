import os
from pathlib import Path
class Settings:
    database_url = os.getenv("DATABASE_URL", "sqlite:///./career_studio.db")
    storage_dir = Path(os.getenv("STORAGE_DIR", "./storage"))
    owner_id = os.getenv("OWNER_ID", "local-owner")
    ai_provider = os.getenv("AI_PROVIDER", "dify")
    dify_base_url = os.getenv("DIFY_BASE_URL", "").rstrip("/")
    dify_timeout_seconds = float(os.getenv("DIFY_TIMEOUT_SECONDS", "60"))
    dify_deployment = os.getenv("DIFY_DEPLOYMENT", "Dify 服务")
    dify_suggest_api_key = os.getenv("DIFY_SUGGEST_API_KEY", "")
    dify_suggest_version = os.getenv("DIFY_SUGGEST_VERSION", "")
    dify_suggest_published = os.getenv("DIFY_SUGGEST_PUBLISHED", "false").lower() == "true"
    dify_suggest_evaluated = os.getenv("DIFY_SUGGEST_EVALUATED", "false").lower() == "true"
    dify_audit_api_key = os.getenv("DIFY_AUDIT_API_KEY", "")
    dify_audit_version = os.getenv("DIFY_AUDIT_VERSION", "")
    dify_audit_published = os.getenv("DIFY_AUDIT_PUBLISHED", "false").lower() == "true"
    dify_audit_evaluated = os.getenv("DIFY_AUDIT_EVALUATED", "false").lower() == "true"

settings = Settings()
