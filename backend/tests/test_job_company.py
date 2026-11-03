"""岗位公司名与 JD 图片：创建、读取、更新/清空、旧数据、非法前缀、超长、草稿不可改，
并在独立临时库验证迁移 0019 的 upgrade→downgrade 0018→upgrade 往返。

沿用 conftest 的临时 SQLite 与 AUTH_DISABLED=true（owner=local-owner）；
迁移用例把 DATABASE_URL 指向 tmp_path，绝不碰开发库。
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.db.session import SessionLocal
from app.main import app
from app.models import Job, JobVersion

client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]
PNG = "data:image/png;base64,iVBORw0KGgo="
WEBP = "data:image/webp;base64,UklGRg=="


def _create(title="后端工程师", **extra):
    """通过 API 创建岗位；响应结构同时用于断言 company 与首版 jd_image。"""
    response = client.post("/api/jobs", json={"title": title, "jd_text": "JD 原文", **extra})
    assert response.status_code == 200, response.text
    return response.json()


def _listed(job_id):
    """从 GET /api/jobs 取回指定岗位，验证列表接口真的透出两字段。"""
    response = client.get("/api/jobs")
    assert response.status_code == 200, response.text
    return next(item for item in response.json() if item["id"] == job_id)


def test_create_job_with_company_and_image_visible_in_list():
    """场景：带公司名和 PNG data URL 创建岗位；预期创建响应与 GET /api/jobs 都返回两字段。"""
    job = _create(company=" 星海科技 ", jd_image=PNG)

    assert job["company"] == "星海科技"
    assert job["versions"][0]["jd_image"] == PNG

    listed = _listed(job["id"])
    assert listed["company"] == "星海科技"
    assert listed["versions"][0]["jd_image"] == PNG


def test_update_job_company_and_image_then_clear():
    """场景：草稿先改公司/换图，再省略字段保存，最后传空串；预期省略=保留，空串=清空。"""
    job = _create(company="旧公司", jd_image=PNG)
    vid = job["versions"][0]["id"]

    updated = client.put(
        f"/api/job-versions/{vid}",
        json={"title": "后端工程师", "jd_text": "JD v2", "company": "新公司", "jd_image": WEBP},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["company"] == "新公司"
    assert updated.json()["jd_image"] == WEBP

    # 旧调用方只传 title/jd_text：None 语义必须保留已有公司名和图片。
    kept = client.put(f"/api/job-versions/{vid}", json={"title": "后端工程师", "jd_text": "JD v3"})
    assert kept.status_code == 200, kept.text
    assert kept.json()["company"] == "新公司"
    assert kept.json()["jd_image"] == WEBP

    cleared = client.put(
        f"/api/job-versions/{vid}",
        json={"title": "后端工程师", "jd_text": "JD v3", "company": "", "jd_image": ""},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["company"] == ""
    assert cleared.json()["jd_image"] == ""

    listed = _listed(job["id"])
    assert listed["company"] == ""
    assert listed["versions"][0]["jd_image"] == ""


def test_legacy_job_without_new_columns_serializes_empty():
    """场景：迁移前就存在的旧岗位（两列为 NULL）；预期接口返回空串，前端无需判 null。"""
    with SessionLocal() as session:
        job = Job(owner_id="local-owner", title="旧岗位")
        session.add(job)
        session.commit()
        job_id = job.id

    listed = _listed(job_id)
    assert listed["company"] == ""
    assert listed["versions"] == []


def test_invalid_image_prefix_is_dropped_not_500():
    """场景：传入普通 URL / SVG data URL；预期服务端丢弃存 NULL，创建仍成功且返回空串。"""
    for bad in ("https://example.com/jd.png", "data:image/svg+xml;base64,PHN2Zz4="):
        job = _create(title="非法前缀岗位", jd_image=bad)
        assert job["versions"][0]["jd_image"] == ""
        with SessionLocal() as session:
            version = session.query(JobVersion).filter_by(id=job["versions"][0]["id"]).one()
            assert version.jd_image is None

    # 更新时传非法前缀同样被丢弃（相当于清空），不能 500。
    job = _create(company="公司", jd_image=PNG)
    vid = job["versions"][0]["id"]
    updated = client.put(
        f"/api/job-versions/{vid}",
        json={"title": "后端工程师", "jd_text": "JD", "jd_image": "not-a-data-url"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["jd_image"] == ""


def test_oversized_company_or_image_rejected_422():
    """场景：公司名超 200 字、图片超 1_200_000 字符；预期请求被 422 拒绝，不落库。"""
    assert client.post("/api/jobs", json={"title": "岗位", "company": "公" * 201}).status_code == 422

    huge = "data:image/png;base64," + "A" * 1_200_000
    assert client.post("/api/jobs", json={"title": "岗位", "jd_image": huge}).status_code == 422

    job = _create()
    vid = job["versions"][0]["id"]
    update = client.put(
        f"/api/job-versions/{vid}",
        json={"title": "后端工程师", "jd_text": "JD", "jd_image": huge},
    )
    assert update.status_code == 422


def test_confirmed_job_still_rejects_company_and_image_update():
    """场景：岗位确认后改公司/图片；预期沿用 confirmed_job_immutable，原值不变。"""
    job = _create(company="已确认公司")
    vid = job["versions"][0]["id"]
    assert client.put(
        f"/api/job-versions/{vid}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}]},
    ).status_code == 200
    assert client.post(f"/api/job-versions/{vid}/confirm").status_code == 200

    response = client.put(
        f"/api/job-versions/{vid}",
        json={"title": "改标题", "jd_text": "改 JD", "company": "改公司", "jd_image": PNG},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "confirmed_job_immutable"

    listed = _listed(job["id"])
    assert listed["company"] == "已确认公司"
    assert listed["versions"][0]["jd_image"] == ""


def test_new_version_copies_company_and_jd_image():
    """场景：确认首版后新建 draft；预期新版本复制 JD 图片，版本历史能读到图片，公司名保持岗位级。"""
    job = _create(company="星海科技", jd_image=PNG)
    vid = job["versions"][0]["id"]
    assert client.put(
        f"/api/job-versions/{vid}/requirements",
        json={"requirements": [{"category": "skill", "text": "Python", "weight": 1, "required": True, "position": 0}]},
    ).status_code == 200
    assert client.post(f"/api/job-versions/{vid}/confirm").status_code == 200

    created = client.post(f"/api/jobs/{job['id']}/versions", json={"from_version_id": vid})
    assert created.status_code == 200, created.text
    assert created.json()["jd_image"] == PNG

    history = client.get(f"/api/jobs/{job['id']}/versions").json()
    assert [item["jd_image"] for item in history] == [PNG, PNG]
    assert _listed(job["id"])["company"] == "星海科技"


def _migration_config(url: str) -> Config:
    """复用项目 alembic 配置，但把连接固定到临时库。"""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    config.set_main_option("sqlalchemy.url", url)
    return config


def _columns(url: str, table: str) -> dict[str, dict]:
    engine = create_engine(url)
    try:
        return {column["name"]: column for column in inspect(engine).get_columns(table)}
    finally:
        engine.dispose()


def test_migration_0019_upgrade_downgrade_upgrade_roundtrip(tmp_path, monkeypatch):
    """场景：独立临时库先到 0018，再到 0019，回滚 0018，再升级；预期列随迁移出现/消失。"""
    url = f"sqlite:///{(tmp_path / 'job-company-migration.db').as_posix()}"
    # alembic/env.py 以 DATABASE_URL 为准，必须在执行迁移前覆盖。
    monkeypatch.setenv("DATABASE_URL", url)
    config = _migration_config(url)

    command.upgrade(config, "0018")
    assert "company" not in _columns(url, "jobs")
    assert "jd_image" not in _columns(url, "job_versions")

    command.upgrade(config, "0019")
    jobs = _columns(url, "jobs")
    versions = _columns(url, "job_versions")
    assert jobs["company"]["nullable"] is True
    assert versions["jd_image"]["nullable"] is True

    command.downgrade(config, "0018")
    assert "company" not in _columns(url, "jobs")
    assert "jd_image" not in _columns(url, "job_versions")

    command.upgrade(config, "head")
    assert "company" in _columns(url, "jobs")
    assert "jd_image" in _columns(url, "job_versions")
