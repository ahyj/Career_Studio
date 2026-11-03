"""模板契约测试：0018 的 6 套 + 0021 的参考项目 9 套、旧 v1 零改动、layout 感知、可逆迁移。

0021 起模板墙是参考项目的 9 套（旧 6 套保留但不再发布）；本文件仍验证旧行 HTML/CSS
逐字节不受影响，以及「每模板只暴露最新发布版」的列表契约。

模板是全局内置数据，不属于某个 owner；这里锁定三件事：
1. /api/templates 每个模板只返回最新发布版本，共 9 条且顺序稳定；
2. 旧 v1 行内容与历史迁移常量逐字节相同（发布后不可原地修改）；
3. 新模板都消费 layout（顺序/标题/配色/分隔线）且不含外部资源。
"""
import importlib.util
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, create_engine, func, select

from app.db.session import SessionLocal
from app.main import app
from app.models import ResumeVersion, TemplateVersion
from app.services.render import render_html

client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]

CLASSIC_TEMPLATE_ID = "00000000-0000-4000-8000-000000000001"
MODERN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000002"
COMPACT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000003"
MODERN_CLEAN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000004"
ELEGANT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000005"
OPEN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000006"
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"
MODERN_VERSION_ID = "00000000-0000-4000-8000-000000000012"
COMPACT_VERSION_ID = "00000000-0000-4000-8000-000000000013"
CLASSIC_V2_VERSION_ID = "00000000-0000-4000-8000-000000000021"
MODERN_V2_VERSION_ID = "00000000-0000-4000-8000-000000000022"
COMPACT_V2_VERSION_ID = "00000000-0000-4000-8000-000000000023"
MODERN_CLEAN_VERSION_ID = "00000000-0000-4000-8000-000000000024"
ELEGANT_VERSION_ID = "00000000-0000-4000-8000-000000000025"
OPEN_VERSION_ID = "00000000-0000-4000-8000-000000000026"

PHOTO_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _load_migration(filename: str):
    """按路径加载历史迁移模块，读取当年写入的 HTML/CSS 常量做逐字节比对。"""
    path = BACKEND_ROOT / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location(f"legacy_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _layout_version() -> str:
    """造一个 confirmed 版本：自定义版式 + 照片 + 荣誉，覆盖全部 6 个模块。"""
    resume = client.post("/api/resumes", json={"title": "模板 v2 测试"}).json()
    version = resume["versions"][0]
    items = [
        {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com", "photo": PHOTO_DATA_URL}, "position": 0},
        {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
        {"item_type": "experience", "data": {"company": "示例科技", "role": "高级后端", "period": "2021-至今", "bullets": ["重构订单系统"]}, "position": 2},
        {"item_type": "project", "data": {"name": "任务平台", "period": "2023", "tech": ["FastAPI"], "text": "设计任务租约"}, "position": 3},
        {"item_type": "education", "data": {"school": "示例大学", "degree": "本科", "major": "计算机", "period": "2015-2019"}, "position": 4},
        {"item_type": "skills", "data": {"skills": ["Python", "FastAPI"]}, "position": 5},
        {"item_type": "honor", "data": {"title": "优秀员工", "description": "年度评选", "period": "2023"}, "position": 6},
        {
            "item_type": "layout",
            "data": {
                "section_order": ["honors", "skills", "summary", "experience", "projects", "education"],
                "section_titles": {"summary": "关于我"},
                "title_color": "#8b1e3f",
                "line_color": "#123456",
                "line_width": 2,
                "show_lines": True,
            },
            "position": 7,
        },
    ]
    saved = client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    assert saved.status_code == 200, saved.text
    assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return version["id"]


def _render(version_id: str, template_version_id: str) -> str:
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version_id).one()
        return render_html(row, session.get(TemplateVersion, template_version_id))


def test_templates_api_returns_nine_reference_templates_in_contract_order():
    """场景：0021 迁移后请求 /api/templates；预期 9 条参考项目模板、每模板只返回最新版。"""
    rows = client.get("/api/templates").json()

    assert len(rows) == 9
    assert [row["name"] for row in rows] == [
        "经典模板", "开放两栏", "标题背景色", "标题背景浅色", "简洁单栏",
        "经典两栏", "现代简约", "优雅知性", "紧凑实用",
    ]
    assert [row["template_id"] for row in rows] == [
        "00000000-0000-4000-8000-000000000007",
        "00000000-0000-4000-8000-000000000008",
        "00000000-0000-4000-8000-000000000009",
        "00000000-0000-4000-8000-000000000010",
        "00000000-0000-4000-8000-000000000011",
        "00000000-0000-4000-8000-000000000012",
        "00000000-0000-4000-8000-000000000013",
        "00000000-0000-4000-8000-000000000014",
        "00000000-0000-4000-8000-000000000015",
    ]
    assert [row["version_id"] for row in rows] == [
        "00000000-0000-4000-8000-000000000027",
        "00000000-0000-4000-8000-000000000028",
        "00000000-0000-4000-8000-000000000029",
        "00000000-0000-4000-8000-000000000030",
        "00000000-0000-4000-8000-000000000031",
        "00000000-0000-4000-8000-000000000032",
        "00000000-0000-4000-8000-000000000033",
        "00000000-0000-4000-8000-000000000034",
        "00000000-0000-4000-8000-000000000035",
    ]
    assert [row["number"] for row in rows] == [1] * 9
    assert [row["layout"] for row in rows] == [
        "bizblue", "open", "titlebg", "titlebglight", "clean", "classic", "modern", "elegant", "compact",
    ]
    assert all(row["description"] for row in rows)


def test_old_v1_template_rows_are_unchanged():
    """场景：0018 升级后读旧 v1 行；预期 HTML/CSS 与历史迁移常量逐字节相同。"""
    legacy_0007 = _load_migration("0007_documents.py")
    legacy_0014 = _load_migration("0014_third_template.py")
    with SessionLocal() as session:
        classic = session.get(TemplateVersion, CLASSIC_VERSION_ID)
        modern = session.get(TemplateVersion, MODERN_VERSION_ID)
        compact = session.get(TemplateVersion, COMPACT_VERSION_ID)

        assert (classic.number, classic.layout, classic.html, classic.css) == (
            1,
            "single_column",
            legacy_0007.SINGLE_COLUMN_HTML,
            legacy_0007.BASE_CSS,
        )
        assert (modern.number, modern.layout, modern.html, modern.css) == (
            1,
            "two_column",
            legacy_0007.TWO_COLUMN_HTML,
            legacy_0007.BASE_CSS,
        )
        assert (compact.number, compact.layout, compact.html, compact.css) == (
            1,
            "compact",
            legacy_0014.COMPACT_HTML,
            legacy_0014.COMPACT_CSS,
        )

        # 0021 起旧 6 套不再出现在模板墙（published=False），但行与 HTML 原样保留，
        # 历史 documents 仍靠这些行复现；新 v2 行同样保留、不删除。
        assert not classic.published and not modern.published and not compact.published
        for version_id in (CLASSIC_V2_VERSION_ID, MODERN_V2_VERSION_ID, COMPACT_V2_VERSION_ID):
            row = session.get(TemplateVersion, version_id)
            assert row.number == 2 and not row.published


def test_layout_aware_templates_render_order_colors_and_photo():
    """场景：自定义 layout 渲染 6 套模板；预期顺序/配色/照片/荣誉都生效且无外部资源。"""
    version_id = _layout_version()
    template_ids = [
        CLASSIC_V2_VERSION_ID,
        MODERN_V2_VERSION_ID,
        COMPACT_V2_VERSION_ID,
        MODERN_CLEAN_VERSION_ID,
        ELEGANT_VERSION_ID,
        OPEN_VERSION_ID,
    ]
    for template_id in template_ids:
        html = _render(version_id, template_id)

        # 配色/分隔线来自 layout，模板通过 body 上的 CSS 变量消费。
        assert "--accent:#8b1e3f" in html, template_id
        assert "--line:#123456" in html, template_id
        assert "--line-width:2px" in html, template_id
        assert "var(--accent)" in html, template_id

        # 模块顺序按 section_order：荣誉在技能前、技能在简介前。
        assert html.index("荣誉证书") < html.index("专业技能") < html.index("关于我"), template_id
        assert "优秀员工" in html and "年度评选" in html, template_id
        assert "张明" in html and "示例科技" in html, template_id
        # 照片走 data URL 内联，不使用文件/网络地址；形状类名来自投影。
        assert PHOTO_DATA_URL in html, template_id

        # 安全边界：无脚本、无网络、无外部字体、无表单；模板无未渲染的占位符。
        for forbidden in ("<script", "http://", "https://", "@import", "url(", "<form"):
            assert forbidden not in html, (template_id, forbidden)
        assert "{{" not in html and "{%" not in html, template_id
        assert "Microsoft YaHei" in html and "SimSun" in html, template_id


def test_show_lines_false_removes_divider_class():
    """场景：show_lines=false；预期 body 不带 lines 类（模板由此不画分隔线）。"""
    resume = client.post("/api/resumes", json={"title": "无分隔线"}).json()
    version = resume["versions"][0]
    items = [
        {"item_type": "basics", "data": {"name": "李四"}, "position": 0},
        {"item_type": "layout", "data": {"show_lines": False, "title_color": "#000000"}, "position": 1},
    ]
    client.put(f"/api/resume-versions/{version['id']}/items", json={"revision": version["revision"], "items": items})
    client.post(f"/api/resume-versions/{version['id']}/confirm")

    html = _render(version["id"], CLASSIC_V2_VERSION_ID)
    assert 'class="lines"' not in html
    assert 'class=""' in html
    assert "--accent:#000000" in html


def test_html_preview_allows_draft_with_layout_options():
    """场景：draft 版本 + 字号/页边距请求 HTML 预览；预期 200 且注入版式，PDF 仍拒绝草稿。"""
    resume = client.post("/api/resumes", json={"title": "草稿 HTML 预览"}).json()
    version = resume["versions"][0]
    client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": [{"item_type": "basics", "data": {"name": "李四"}}]},
    )

    preview = client.get(
        f"/api/resume-versions/{version['id']}/preview",
        params={"template_version_id": CLASSIC_V2_VERSION_ID, "font_size": 12, "margin_mm": 20},
    )
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("text/html")
    # 字号由 _render_options 注入到 head，证明 query 参数确实透传到渲染器。
    assert "font-size:12.0pt" in preview.text
    assert "李四" in preview.text
    # 草稿可以预览但不能导出 PDF：导出闸门不受预览放宽影响。
    assert client.get(f"/api/resume-versions/{version['id']}/preview.pdf").status_code == 400


def _table_counts(engine) -> tuple[int, int, int]:
    """反射三张表统计（模板, 版本, 已发布版本）数量，避免测试里写裸 SQL。"""
    metadata = MetaData()
    templates = Table("templates", metadata, autoload_with=engine)
    versions = Table("template_versions", metadata, autoload_with=engine)
    with engine.connect() as connection:
        template_count = connection.execute(select(func.count()).select_from(templates)).scalar_one()
        version_count = connection.execute(select(func.count()).select_from(versions)).scalar_one()
        published_count = connection.execute(
            select(func.count()).select_from(versions).where(versions.c.published.is_(True))
        ).scalar_one()
    return template_count, version_count, published_count


def test_template_migration_downgrade_and_upgrade_roundtrip(tmp_path, monkeypatch):
    """场景：独立临时库 upgrade head → downgrade 0017 → upgrade head。

    预期：0018 后 6 套 9 版；0021 再加 9 套 9 版，head 共 15 套 18 版、其中 9 条发布；
    回滚 0017 后回到 3 套 3 条；再升级恢复。证明迁移只追加行且可逆。
    """
    database_url = f"sqlite:///{(tmp_path / 'templates-v2.db').as_posix()}"
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    config.set_main_option("sqlalchemy.url", database_url)
    # env.py 优先读环境变量：临时指向独立库，避免升级/回滚会话级测试库。
    monkeypatch.setenv("DATABASE_URL", database_url)

    engine = create_engine(database_url)
    try:
        command.upgrade(config, "head")
        assert _table_counts(engine) == (15, 18, 9)

        command.downgrade(config, "0017")
        assert _table_counts(engine) == (3, 3, 3)

        command.upgrade(config, "head")
        assert _table_counts(engine) == (15, 18, 9)
    finally:
        engine.dispose()
