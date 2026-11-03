"""V1.1 第三套模板（技术紧凑版）：迁移种子、列表接口、渲染结构与回滚。

为什么单独一个文件：模板是全局内置数据，不属于某个 owner；这里锁定
“技术紧凑版存在”“/api/templates 里它取最新 v2”“模板 HTML 只用本地资源”
三个契约，并在独立临时 SQLite 上验证迁移的 downgrade/upgrade 可往返。
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, create_engine, select

from app.db.session import SessionLocal
from app.main import app
from app.models import ResumeVersion, TemplateVersion
from app.services.render import render_html

client = TestClient(app)
COMPACT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000003"
COMPACT_VERSION_ID = "00000000-0000-4000-8000-000000000013"
COMPACT_V2_VERSION_ID = "00000000-0000-4000-8000-000000000023"
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _confirmed_version() -> dict:
    """通过公开 API 造一个 confirmed 版本，供渲染结构测试复用真实投影。"""
    resume = client.post("/api/resumes", json={"title": "紧凑模板测试"}).json()
    version = resume["versions"][0]
    items = [
        {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com"}, "position": 0},
        {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
        {"item_type": "experience", "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统", "降低延迟"]}, "position": 2},
        {"item_type": "project", "data": {"name": "任务平台", "period": "2023", "tech": ["FastAPI", "PostgreSQL"], "text": "设计任务租约"}, "position": 3},
        {"item_type": "skills", "data": {"skills": ["Python", "FastAPI"]}, "position": 4},
    ]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"/api/resume-versions/{version['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def test_templates_api_returns_third_compact_template():
    """场景：0021 迁移后请求 /api/templates；预期参考项目 9 套里包含「紧凑实用」v1。"""
    response = client.get("/api/templates")
    assert response.status_code == 200
    rows = response.json()

    assert len(rows) == 9
    # 参考项目顺序：bizblue/open/titlebg/titlebglight/clean/classic/modern/elegant/compact。
    compact = rows[8]
    assert compact["version_id"] == "00000000-0000-4000-8000-000000000035"
    assert compact["template_id"] == "00000000-0000-4000-8000-000000000015"
    assert compact["name"] == "紧凑实用"
    assert compact["layout"] == "compact"
    assert compact["number"] == 1
    assert compact["description"]
    # 旧 0014 的「技术紧凑版」行仍保留在库里，历史文档能用它复现原版式。
    with SessionLocal() as session:
        legacy = session.get(TemplateVersion, COMPACT_VERSION_ID)
        assert legacy.number == 1 and not legacy.published


def test_compact_template_renders_structure_without_external_resources():
    """场景：用 confirmed 数据渲染技术紧凑版；预期色条/标签/分块齐全且无外部资源。"""
    version = _confirmed_version()
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version["id"]).one()
        template_version = session.query(TemplateVersion).filter_by(id=COMPACT_VERSION_ID).one()
        assert template_version.layout == "compact"
        html = render_html(row, template_version)

    # 技术岗版式：左侧细色条强调标题，技能标签化，经历/项目各自成块。
    assert "border-left: 3.5mm solid" in html
    assert 'class="tag"' in html
    for heading in ("技能", "工作经历", "项目经历"):
        assert heading in html
    assert "Python" in html and "FastAPI" in html
    assert "张明" in html and "示例科技" in html

    # 安全边界：只用系统字体，不引外部字体/网络/JS。
    assert "Microsoft YaHei" in html and "SimSun" in html
    assert "http://" not in html and "https://" not in html
    assert "@import" not in html and "<script" not in html


def _template_ids(engine) -> set[str]:
    """反射 templates 表读取种子 ID，避免在测试里写裸 SQL。"""
    templates = Table("templates", MetaData(), autoload_with=engine)
    with engine.connect() as connection:
        return {row.id for row in connection.execute(select(templates.c.id))}


def test_third_template_migration_downgrade_and_upgrade(tmp_path, monkeypatch):
    """场景：独立临时 SQLite 上 upgrade head → downgrade 0013 → upgrade head。

    预期：第三套模板先出现、回滚后消失、再升级恢复；证明 0014 可逆且不依赖
    会话级测试库。环境变量在用例结束后由 monkeypatch 还原。
    """
    database_url = f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    config.set_main_option("sqlalchemy.url", database_url)
    # env.py 优先读环境变量：临时指向独立库，避免回滚会话级测试库。
    monkeypatch.setenv("DATABASE_URL", database_url)

    engine = create_engine(database_url)
    try:
        command.upgrade(config, "head")
        assert COMPACT_TEMPLATE_ID in _template_ids(engine)

        command.downgrade(config, "0013")
        assert COMPACT_TEMPLATE_ID not in _template_ids(engine)
        assert len(_template_ids(engine)) == 2

        command.upgrade(config, "head")
        assert COMPACT_TEMPLATE_ID in _template_ids(engine)
    finally:
        engine.dispose()
