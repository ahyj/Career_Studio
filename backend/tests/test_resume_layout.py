"""简历增强投影（layout/honor/photo）的服务端兜底回归测试。

这些用例锁定“不能信任前端”的边界：section_order/小标题/颜色/分隔线/照片
都要在 project_resume 里收敛成合法值，否则非法输入会直接进模板的 CSS/HTML。
"""
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models import ResumeVersion
from app.services.documents import (
    DEFAULT_LINE_COLOR,
    DEFAULT_TITLE_COLOR,
    LAYOUT_SECTION_KEYS,
    PHOTO_MAX_CHARS,
    project_resume,
)

client = TestClient(app)

# 1x1 PNG：只用于验证 data URL 能完整走通投影，不是真实照片。
PHOTO_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _version(items: list[dict], confirm: bool = True) -> str:
    """经公开 API 造一个 draft/confirmed 版本，返回版本 ID。"""
    resume = client.post("/api/resumes", json={"title": "版式投影测试"}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200, saved.text
    if confirm:
        assert client.post(f"/api/resume-versions/{version['id']}/confirm").status_code == 200
    return version["id"]


def _project(version_id: str, allow_draft: bool = False) -> dict:
    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version_id).one()
        return project_resume(row, allow_draft=allow_draft)


def test_layout_defaults_when_no_layout_item():
    """场景：简历没有 layout 条目；预期默认 6 个模块顺序、默认小标题与配色。"""
    version_id = _version([{"item_type": "basics", "data": {"name": "张三"}}])
    projected = _project(version_id)

    layout = projected["layout"]
    assert [section["key"] for section in layout["sections"]] == LAYOUT_SECTION_KEYS
    assert [section["title"] for section in layout["sections"]] == [
        "个人简介",
        "工作经历",
        "项目经历",
        "教育经历",
        "专业技能",
        "荣誉证书",
    ]
    assert layout["title_color"] == DEFAULT_TITLE_COLOR
    assert layout["line_color"] == DEFAULT_LINE_COLOR
    assert layout["line_width"] == 1
    assert layout["show_lines"] is True


def test_layout_order_titles_colors_and_lines_are_honored():
    """场景：合法的自定义版式；预期顺序/小标题/配色/线宽原样进入投影。"""
    version_id = _version([
        {"item_type": "basics", "data": {"name": "张三"}},
        {
            "item_type": "layout",
            "data": {
                "section_order": ["skills", "summary"],
                "section_titles": {"summary": "关于我", "skills": ""},
                "title_color": "#112233",
                "line_color": "#445566",
                "line_width": 2,
                "show_lines": True,
            },
        },
    ])
    layout = _project(version_id)["layout"]

    keys = [section["key"] for section in layout["sections"]]
    # 未出现的模块按默认顺序补到末尾，保证 6 个模块一个不少。
    assert keys == ["skills", "summary", "experience", "projects", "education", "honors"]
    titles = {section["key"]: section["title"] for section in layout["sections"]}
    assert titles["summary"] == "关于我"
    # 空字符串小标题不是合法覆盖，回落默认值。
    assert titles["skills"] == "专业技能"
    assert layout["title_color"] == "#112233"
    assert layout["line_color"] == "#445566"
    assert layout["line_width"] == 2
    assert layout["show_lines"] is True


def test_layout_invalid_values_fall_back_to_defaults():
    """场景：未知/重复/非法类型的版式值；预期逐项回落，不把脏值拼进 CSS。"""
    version_id = _version([
        {
            "item_type": "layout",
            "data": {
                "section_order": ["hack", "summary", "summary", 123, "skills"],
                "section_titles": {"summary": 42, "unknown": "x"},
                "title_color": "red",
                "line_color": "#12345",
                "line_width": 99,
                "show_lines": "false",
            },
        },
    ])
    layout = _project(version_id)["layout"]

    keys = [section["key"] for section in layout["sections"]]
    assert keys == ["summary", "skills", "experience", "projects", "education", "honors"]
    assert len(keys) == len(set(keys))
    titles = {section["key"]: section["title"] for section in layout["sections"]}
    assert titles["summary"] == "个人简介"
    assert layout["title_color"] == DEFAULT_TITLE_COLOR
    assert layout["line_color"] == DEFAULT_LINE_COLOR
    assert layout["line_width"] == 1
    # 字符串 "false" 不是布尔值，按默认显示分隔线处理。
    assert layout["show_lines"] is True


def test_layout_line_width_zero_and_show_lines_false_disable_lines():
    """场景：line_width=0 或 show_lines=false；预期两者等价，show_lines 为 False。"""
    zero_width = _project(_version([{"item_type": "layout", "data": {"line_width": 0}}]))["layout"]
    assert zero_width["line_width"] == 0
    assert zero_width["show_lines"] is False

    hidden = _project(_version([{"item_type": "layout", "data": {"show_lines": False}}]))["layout"]
    assert hidden["show_lines"] is False


def test_only_first_layout_item_is_used():
    """场景：条目里出现多条 layout；预期只认第一条，后面的忽略。"""
    version_id = _version([
        {"item_type": "layout", "data": {"title_color": "#111111"}},
        {"item_type": "layout", "data": {"title_color": "#222222"}},
    ])
    assert _project(version_id)["layout"]["title_color"] == "#111111"


def test_photo_data_url_kept_and_oversize_dropped():
    """场景：合法照片保留；超长/前缀不合法的照片静默丢弃，不阻断投影。"""
    accepted = _project(_version([
        {"item_type": "basics", "data": {"name": "张三", "photo": PHOTO_DATA_URL, "photo_shape": "round"}},
    ]))["basics"]
    assert accepted["photo"] == PHOTO_DATA_URL
    assert accepted["photo_shape"] == "round"

    oversize = "data:image/png;base64," + "A" * (PHOTO_MAX_CHARS + 1)
    dropped = _project(_version([
        {"item_type": "basics", "data": {"name": "张三", "photo": oversize}},
    ]))["basics"]
    assert dropped["photo"] == ""

    for invalid in ("http://example.com/a.png", "data:image/gif;base64,AAAA", "", 123):
        projected = _project(_version([
            {"item_type": "basics", "data": {"name": "张三", "photo": invalid}},
        ]))["basics"]
        assert projected["photo"] == ""

    # 形状只认 round，其它值（含缺失）回落 rect。
    assert dropped["photo_shape"] == "rect"
    assert _project(_version([
        {"item_type": "basics", "data": {"name": "张三", "photo_shape": "star"}},
    ]))["basics"]["photo_shape"] == "rect"


def test_honor_item_is_projected():
    """场景：honor 条目；预期 title/description/period 进入 sections.honors，text 作为描述兜底。"""
    version_id = _version([
        {"item_type": "honor", "data": {"title": "优秀员工", "description": "年度评选", "period": "2023"}},
        {"item_type": "honor", "data": {"title": "技术认证", "text": "云平台工程师"}},
    ])
    honors = _project(version_id)["sections"]["honors"]

    assert honors[0] == {"title": "优秀员工", "description": "年度评选", "period": "2023"}
    assert honors[1]["title"] == "技术认证"
    assert honors[1]["description"] == "云平台工程师"


def test_allow_draft_only_for_explicit_preview_projection():
    """场景：draft 版本在默认参数下拒绝投影，allow_draft=True 时允许。"""
    version_id = _version([{"item_type": "basics", "data": {"name": "草稿"}}], confirm=False)

    with SessionLocal() as session:
        row = session.query(ResumeVersion).filter_by(id=version_id).one()
        try:
            project_resume(row)
            raise AssertionError("draft 版本默认不应允许投影")
        except ValueError as error:
            assert str(error) == "confirmed_version_required"

    assert _project(version_id, allow_draft=True)["basics"]["name"] == "草稿"


def test_hidden_items_do_not_reach_projection():
    """场景：条目标记为不可见；预期不进入投影（与原行为一致）。"""
    version_id = _version([
        {"item_type": "basics", "data": {"name": "张三"}, "position": 0},
        {"item_type": "experience", "data": {"company": "隐藏公司"}, "position": 1, "visible": False},
    ])
    assert _project(version_id)["sections"]["experience"] == []
