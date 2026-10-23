"""真实 WF-02 smoke：JD 文本 → Dify 抽取要求候选（临时库，不写开发数据）。

前置：.env 配置 DIFY_BASE_URL + DIFY_EXTRACT_*（或 DIFY_JD_EXTRACT_*）且应用已发布/评估。
只返回候选，不落库；source_quote 必须能在 JD 原文中找到。
"""
import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
temp_root = Path(tempfile.mkdtemp(prefix="career-jd-smoke-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(temp_root / 'smoke.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(temp_root / "storage")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

config = Config(str(BACKEND / "alembic.ini"))
config.set_main_option("script_location", str(BACKEND / "alembic"))
config.set_main_option("prepend_sys_path", str(BACKEND))
config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
command.upgrade(config, "head")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402

JD_TEXT = "负责交易系统后端开发，熟悉 Python 与 PostgreSQL；有 Kubernetes 经验者优先。"


def main() -> int:
    missing = [
        name for name, ok in {
            "DIFY_BASE_URL": bool(settings.dify_base_url),
            "DIFY_EXTRACT_API_KEY": bool(settings.dify_jd_extract_api_key),
            "DIFY_EXTRACT_VERSION": bool(settings.dify_jd_extract_version),
            "DIFY_EXTRACT_PUBLISHED=true": settings.dify_jd_extract_published,
            "DIFY_EXTRACT_EVALUATED=true": settings.dify_jd_extract_evaluated,
        }.items() if not ok
    ]
    if missing:
        print("WF-02 配置未就绪：" + ", ".join(missing))
        return 1

    client = TestClient(app)
    job = client.post("/api/jobs", json={"title": "WF-02 smoke", "jd_text": JD_TEXT}).json()
    version_id = job["versions"][0]["id"]
    response = client.post(f"/api/job-versions/{version_id}/extract-requirements")
    if response.status_code != 200:
        print(json.dumps({"status": "failed", "http": response.status_code, "body": response.text[:800]}, ensure_ascii=False))
        return 2
    body = response.json()
    source_quotes = [item["source_quote"] for item in body["requirements"]]
    bad_quotes = [quote for quote in source_quotes if quote not in JD_TEXT]
    summary = {
        "status": "succeeded",
        "workflow_version": body.get("workflow_version"),
        "requirements": len(body["requirements"]),
        "categories": sorted({item["category"] for item in body["requirements"]}),
        "required_count": sum(1 for item in body["requirements"] if item["required"]),
        "needs_review_count": sum(1 for item in body["requirements"] if item["needs_review"]),
        "ambiguities": body.get("ambiguities", []),
        "warnings": body.get("warnings", []),
        "bad_source_quotes": bad_quotes,
        "items": body["requirements"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not bad_quotes else 3


if __name__ == "__main__":
    sys.exit(main())
