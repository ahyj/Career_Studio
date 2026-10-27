import os
from pathlib import Path

from dotenv import load_dotenv

# 优先读取 backend/.env 与仓库根 .env，且不覆盖已在 shell 中设置的变量：
# 测试/CI 会在导入 app 前显式设置 DATABASE_URL 等，load_dotenv 不能把它们改回去。
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent
for _candidate in (_BACKEND_DIR / ".env", _REPO_ROOT / ".env"):
    if _candidate.is_file():
        load_dotenv(_candidate, override=False)

def _env(*names: str) -> str:
    """按顺序取第一个非空环境变量；用于兼容用户已有的变量命名。"""
    for name in names:
        value = os.getenv(name, "")
        if value:
            return value
    return ""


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
    # WF-02 尚未接入后端；先保留配置，接入时复用同一套 DifyClient 逻辑。
    # 兼容两种命名：DIFY_JD_EXTRACT_*（文档）与 DIFY_EXTRACT_*（用户现有 .env）。
    dify_jd_extract_api_key = _env("DIFY_JD_EXTRACT_API_KEY", "DIFY_EXTRACT_API_KEY")
    dify_jd_extract_version = _env("DIFY_JD_EXTRACT_VERSION", "DIFY_EXTRACT_VERSION")
    dify_jd_extract_published = _env("DIFY_JD_EXTRACT_PUBLISHED", "DIFY_EXTRACT_PUBLISHED").lower() == "true"
    dify_jd_extract_evaluated = _env("DIFY_JD_EXTRACT_EVALUATED", "DIFY_EXTRACT_EVALUATED").lower() == "true"
    dify_compare_api_key = os.getenv("DIFY_COMPARE_API_KEY", "")
    dify_compare_version = os.getenv("DIFY_COMPARE_VERSION", "")
    dify_compare_published = os.getenv("DIFY_COMPARE_PUBLISHED", "false").lower() == "true"
    dify_compare_evaluated = os.getenv("DIFY_COMPARE_EVALUATED", "false").lower() == "true"
    # V1.5 内容工作流：A10 求职信 / A9 面试准备 / A4 资料补全。
    # 四个要素（Key/版本/已发布/已评估）齐全才尝试调用，否则走确定性 fallback。
    dify_cover_api_key = os.getenv("DIFY_COVER_API_KEY", "")
    dify_cover_version = os.getenv("DIFY_COVER_VERSION", "")
    dify_cover_published = os.getenv("DIFY_COVER_PUBLISHED", "false").lower() == "true"
    dify_cover_evaluated = os.getenv("DIFY_COVER_EVALUATED", "false").lower() == "true"
    dify_interview_api_key = os.getenv("DIFY_INTERVIEW_API_KEY", "")
    dify_interview_version = os.getenv("DIFY_INTERVIEW_VERSION", "")
    dify_interview_published = os.getenv("DIFY_INTERVIEW_PUBLISHED", "false").lower() == "true"
    dify_interview_evaluated = os.getenv("DIFY_INTERVIEW_EVALUATED", "false").lower() == "true"
    dify_profile_api_key = os.getenv("DIFY_PROFILE_API_KEY", "")
    dify_profile_version = os.getenv("DIFY_PROFILE_VERSION", "")
    dify_profile_published = os.getenv("DIFY_PROFILE_PUBLISHED", "false").lower() == "true"
    dify_profile_evaluated = os.getenv("DIFY_PROFILE_EVALUATED", "false").lower() == "true"
    # A6-CONTENT：审计求职信/面试准备/资料补全内容；未配置时内容仍可生成但标记未审计。
    dify_content_audit_api_key = os.getenv("DIFY_CONTENT_AUDIT_API_KEY", "")
    dify_content_audit_version = os.getenv("DIFY_CONTENT_AUDIT_VERSION", "")
    dify_content_audit_published = os.getenv("DIFY_CONTENT_AUDIT_PUBLISHED", "false").lower() == "true"
    dify_content_audit_evaluated = os.getenv("DIFY_CONTENT_AUDIT_EVALUATED", "false").lower() == "true"
    # V1.1 认证：本地 HTTP 默认 Cookie Secure=false；部署 HTTPS 时置 true。
    auth_cookie_name = os.getenv("AUTH_COOKIE_NAME", "cs_session")
    auth_session_days = int(os.getenv("AUTH_SESSION_DAYS", "7"))
    auth_cookie_secure = os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true"
    auth_disabled = os.getenv("AUTH_DISABLED", "false").lower() == "true"
    initial_admin_password = os.getenv("INITIAL_ADMIN_PASSWORD", "")

settings = Settings()
