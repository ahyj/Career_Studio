"""实时预览端点与 basics 模块化投影的回归测试（契约 v2 §2/§3）。

锁定四件事：
1. POST /api/resume-versions/{vid}/preview-html 用请求体条目渲染，不写库、不涨 revision；
2. draft/confirmed 都可预览，模板/归属校验沿用既有错误码，非法请求体 422；
3. basics.contact 按 fields 配置拼「标签：值」，顺序固定、空值与 show=false 跳过；
4. title 隐藏时 contact 挪进 basics.title，现有模板不会留下孤立的「 · 」。
"""
import uuid
from contextlib import contextmanager

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.models import Document, ResumeVersion, TemplateVersion
from app.schemas.common import ItemIn
from app.services.documents import project_items

client = TestClient(app)
# 已发布模板：经典单栏 v1（固定顺序，便于断言副标题拼接）与 v2（按 layout.sections 排序）。
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"
CLASSIC_V2_VERSION_ID = "00000000-0000-4000-8000-000000000021"

BASICS = {
    "item_type": "basics",
    "data": {"name": "张明", "title": "后端工程师", "city": "上海", "email": "z@example.com", "phone": "13800000000"},
    "position": 0,
}


def _draft_version(items: list[dict], title: str = "实时预览测试") -> str:
    """通过公开 API 造一个保存了 items 的 draft 版本，返回版本 ID。"""
    resume = client.post("/api/resumes", json={"title": title}).json()
    version = resume["versions"][0]
    saved = client.put(
        f"/api/resume-versions/{version['id']}/items",
        json={"revision": version["revision"], "items": items},
    )
    assert saved.status_code == 200, saved.text
    return version["id"]


def _confirmed_version(items: list[dict]) -> str:
    version_id = _draft_version(items)
    assert client.post(f"/api/resume-versions/{version_id}/confirm").status_code == 200
    return version_id


def _items(*payloads: dict) -> list[ItemIn]:
    """把请求体条目 dict 转成 schema 对象，供纯投影函数使用。"""
    return [ItemIn(**payload) for payload in payloads]


def _error_code(response) -> str:
    return response.json()["detail"]["code"]


@contextmanager
def _unpublished(template_version_id: str):
    """临时把模板版本标成未发布，验证 template_not_published 后恢复原状态。

    为什么不新建模板行：测试共用一个临时库，模板/版本数量被其它用例精确断言
    （0021 后 15 套模板、18 个版本），插新行会污染全局计数；临时翻转再恢复不影响任何用例。
    """
    with SessionLocal() as session:
        row = session.get(TemplateVersion, template_version_id)
        original = row.published
        row.published = False
        session.commit()
    try:
        yield
    finally:
        with SessionLocal() as session:
            session.get(TemplateVersion, template_version_id).published = original
            session.commit()


def test_preview_html_renders_unsaved_draft_items_without_writing():
    """场景：草稿版本 + 请求体里未保存的姓名；预期 200 text/html，渲染请求体而非已保存内容。

    同时确认渲染没有副作用：revision 不变、没有新增 Document、已保存条目仍是旧值。
    """
    version_id = _draft_version([BASICS])
    with SessionLocal() as session:
        before_revision = session.query(ResumeVersion).filter_by(id=version_id).one().revision
        before_documents = session.query(Document).count()

    response = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={
            "template_version_id": CLASSIC_VERSION_ID,
            "options": {"font_size": 12, "margin_mm": 20},
            "items": [
                {"item_type": "basics", "data": {"name": "未保存姓名", "title": "后端工程师", "city": "上海"}, "position": 0},
                {"item_type": "project", "data": {"name": "未保存项目", "text": "设计租约"}, "position": 1},
            ],
        },
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/html")
    assert "<section" in response.text
    assert "未保存姓名" in response.text and "未保存项目" in response.text
    assert "张明" not in response.text
    # options 与 /preview 同源，字号由 _render_options 注入 head。
    assert "font-size:12.0pt" in response.text

    with SessionLocal() as session:
        version = session.query(ResumeVersion).filter_by(id=version_id).one()
        assert version.revision == before_revision
        assert session.query(Document).count() == before_documents
        saved = {item.item_type: item.data for item in version.items}
        assert saved["basics"]["name"] == "张明"


def test_preview_html_render_confirmed_version_with_layout_override():
    """场景：confirmed 版本 + 请求体布局覆盖；预期 200，且模块顺序来自请求体 layout。"""
    version_id = _confirmed_version([
        BASICS,
        {"item_type": "experience", "data": {"company": "示例科技", "role": "后端"}, "position": 1},
    ])

    response = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={
            "template_version_id": CLASSIC_V2_VERSION_ID,
            "items": [
                {"item_type": "basics", "data": {"name": "张明"}, "position": 0},
                {"item_type": "experience", "data": {"company": "示例科技", "role": "后端"}, "position": 1},
                {"item_type": "project", "data": {"name": "示例项目", "text": "设计租约"}, "position": 2},
                {"item_type": "layout", "data": {"section_order": ["projects", "experience"]}, "position": 3},
            ],
        },
    )

    assert response.status_code == 200, response.text
    # 请求体 layout 生效：项目经历排在工作经历之前（已保存版本里没有项目条目）。
    assert response.text.index("项目经历") < response.text.index("工作经历")
    assert "示例项目" in response.text


def test_preview_html_rejects_foreign_owner(monkeypatch):
    """场景：用另一个 owner 请求他人版本；预期 404 version_not_found（不泄露存在性）。"""
    version_id = _draft_version([BASICS])

    monkeypatch.setattr(settings, "owner_id", "other-owner")
    response = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={"items": [BASICS]},
    )

    assert response.status_code == 404
    assert _error_code(response) == "version_not_found"


def test_preview_html_template_errors_use_document_error_codes():
    """场景：模板不存在 / 已下架；预期 400 template_not_found / 旧版本仍可预览。

    2026-11-03 旧 6 套模板下架后，旧简历 layout 仍指向旧版本；预览是只读入口，
    显式传旧版本 ID 必须继续能渲染（历史简历不因模板墙换代而打不开）。
    """
    version_id = _draft_version([BASICS])

    missing = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={"template_version_id": str(uuid.uuid4()), "items": [BASICS]},
    )
    assert missing.status_code == 400
    assert _error_code(missing) == "template_not_found"

    with _unpublished(CLASSIC_VERSION_ID):
        retired = client.post(
            f"/api/resume-versions/{version_id}/preview-html",
            json={"template_version_id": CLASSIC_VERSION_ID, "items": [BASICS]},
        )
    assert retired.status_code == 200
    assert "张明" in retired.text


def test_preview_html_item_count_bounds_and_extra_forbid():
    """场景：items 数量越界或出现契约外字段；预期 422，不进入渲染。"""
    version_id = _draft_version([BASICS])

    def _post(body: dict):
        return client.post(f"/api/resume-versions/{version_id}/preview-html", json=body)

    assert _post({"items": []}).status_code == 422
    assert _post({"items": [{"item_type": "skill", "data": {"skills": ["Python"]}}] * 201}).status_code == 422
    assert _post({"items": [BASICS], "unexpected": 1}).status_code == 422
    assert _post({"items": [{**BASICS, "unexpected": 1}]}).status_code == 422
    # 边界值 200 条是合法的，证明上限是“最多 200”而不是“少于 200”。
    assert _post({"items": [BASICS] * 200}).status_code == 200


def test_preview_html_rejects_oversized_html():
    """场景：请求体条目渲染出的 HTML 超过 2MB；预期 400 document_too_large。"""
    version_id = _draft_version([BASICS])
    # 200 条要点 × 11,000 字符 ≈ 2.2MB，刚好越过 MAX_HTML_BYTES 的 2MB 上限。
    huge = {"item_type": "experience", "data": {"bullets": ["x" * 11_000] * 200}, "position": 1}

    response = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={"template_version_id": CLASSIC_VERSION_ID, "items": [BASICS, huge]},
    )

    assert response.status_code == 400
    assert _error_code(response) == "document_too_large"


def test_basics_contact_follows_field_show_and_label():
    """场景：自定义 fields（隐藏电话、城市去标签、追加年限/年龄）；预期 contact 顺序与格式固定。

    name 的 show=false 按契约忽略（姓名始终渲染）；空值字段即使 show=true 也不进 contact；
    title 不参与 contact（模板有独立副标题槽，避免重复）。
    """
    projected = project_items(_items({
        "item_type": "basics",
        "data": {
            "name": "张明",
            "title": "后端工程师",
            "city": "上海",
            "email": "z@example.com",
            "phone": "13800000000",
            "years": "5 年",
            "age": "28",
            "fields": {
                "name": {"show": False, "label": False},
                "title": {"show": True, "label": True},
                "city": {"show": True, "label": False},
                "email": {"show": True, "label": True},
                "phone": {"show": False, "label": True},
                "years": {"show": True, "label": False},
                "age": {"show": True, "label": True},
            },
        },
    }))

    basics = projected["basics"]
    assert basics["name"] == "张明"
    # 顺序 phone→email→city→years→age：电话被隐藏跳过，其余按配置加/去标签。
    assert basics["contact"] == "邮箱：z@example.com · 上海 · 5 年 · 年龄：28"
    assert basics["title"] == "后端工程师"


def test_basics_title_rendered_once_in_subtitle():
    """场景：title 正常展示；预期副标题只出现一次 title（contact 不含 title），不重复。"""
    version_id = _confirmed_version([BASICS])
    response = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={"template_version_id": CLASSIC_VERSION_ID, "items": [BASICS]},
    )

    assert response.status_code == 200, response.text
    assert response.text.count("后端工程师") == 1
    assert "求职意向：" not in response.text


def test_basics_all_fields_hidden_keeps_only_name_and_photo():
    """场景：除姓名外全部 show=false；预期 contact/title 为空，模板只渲染姓名。"""
    fields = {key: {"show": False, "label": True} for key in ("title", "city", "email", "phone", "age", "years")}
    basics = project_items(_items({
        "item_type": "basics",
        "data": {"name": "张明", "title": "后端工程师", "city": "上海", "fields": fields},
    }))["basics"]

    assert basics["name"] == "张明"
    assert basics["contact"] == ""
    assert basics["title"] == ""


def test_basics_hidden_title_moves_contact_to_title_without_dangling_separator():
    """场景：title show=false；预期 contact 挪进 basics.title、contact 置空。

    现有模板是 `{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}`；
    直接在投影层兜底才能让 6 套模板都不出现孤立的「 · 」。
    """
    basics = project_items(_items({
        "item_type": "basics",
        "data": {
            "name": "张明",
            "title": "后端工程师",
            "city": "上海",
            "phone": "13800000000",
            "fields": {"title": {"show": False, "label": True}},
        },
    }))["basics"]

    assert basics["title"] == "电话：13800000000"
    assert basics["contact"] == ""

    version_id = _confirmed_version([{
        "item_type": "basics",
        "data": {
            "name": "张明",
            "title": "后端工程师",
            "city": "上海",
            "phone": "13800000000",
            "fields": {"title": {"show": False, "label": True}},
        },
    }])
    html = client.post(
        f"/api/resume-versions/{version_id}/preview-html",
        json={"template_version_id": CLASSIC_VERSION_ID, "items": [{
            "item_type": "basics",
            "data": {
                "name": "张明",
                "title": "后端工程师",
                "city": "上海",
                "phone": "13800000000",
                "fields": {"title": {"show": False, "label": True}},
            },
        }]},
    ).text
    assert "电话：13800000000" in html
    assert " · </div>" not in html
