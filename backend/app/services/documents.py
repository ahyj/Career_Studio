"""文档渲染的服务层：模板查询、简历投影、文档创建。

为什么把“简历 → 渲染 dict”的投影单独放这里：预览、PDF、DOCX 必须用同一份投影
（docs/02 §11.2），否则用户看到的和导出的会漂移；模板只负责排版，不再从
JSON 里猜字段。投影只读版本条目，不修改原条目，也不复制正文到 documents
（历史可复现靠“版本 + 模板版本 + 文件”引用）。

确认闸门：默认只接受 confirmed 版本；只有 HTML 预览显式传 allow_draft=True，
PDF/DOCX 一律不得传，避免草稿未经确认就被导出成正式文件。
"""
import re

from markupsafe import Markup
from markupsafe import escape as html_escape
from sqlalchemy.orm import Session

from app.models import Document, ResumeVersion, Template, TemplateVersion
from app.services.resumes import active_resume_version


# 模块 key 白名单与默认顺序：模板遍历 layout.sections 决定渲染顺序，
# 服务端必须先兜底排序，不能把前端传来的任意 key 直接塞进模板。
LAYOUT_SECTION_KEYS = ["summary", "experience", "projects", "education", "skills", "honors"]
DEFAULT_SECTION_TITLES = {
    "summary": "个人简介",
    "experience": "工作经历",
    "projects": "项目经历",
    "education": "教育经历",
    "skills": "专业技能",
    "honors": "荣誉证书",
}
DEFAULT_TITLE_COLOR = "#2c3e50"
DEFAULT_LINE_COLOR = "#c3ccd6"
DEFAULT_LINE_WIDTH = 1

# 照片是内联 data URL，字符长度上限与契约 §1.2 一致：超过就整张丢弃。
# 不解析 base64 结构：HTML 预览只做字符串透传，结构非法最多显示不出来，
# 但 JSON 里的 2MB HTML 上限才是真正需要守住的边界。
PHOTO_MAX_CHARS = 800_000
PHOTO_PREFIXES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")
_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")

# 基础信息字段白名单与默认展示配置（契约 §1.1/§2）：模板不再逐字段拼版式，
# 改由服务端输出「带标签的联系信息」contact，因此字段顺序/默认值必须在这里收敛，
# 不能靠前端字段是否出现来隐式决定。age/years 默认不展示，旧数据没有 fields 也一致。
BASICS_FIELDS = ("name", "title", "city", "email", "phone", "age", "years", "website")
# contact 内的固定顺序：契约 §2 定 phone→email→website→city→years→age。title 不参与 contact：
# 6 套模板都有独立的副标题槽（{{ basics.title }}），再拼进 contact 会重复渲染；
# title 只参与 §2 的“title 隐藏时把 contact 挪进 title”兼容处理。
BASICS_CONTACT_ORDER = ("phone", "email", "website", "city", "years", "age")
BASICS_LABELS = {
    "city": "所在地",
    "email": "邮箱",
    "phone": "电话",
    "years": "工作年限",
    "age": "年龄",
    "website": "主页/博客",
}
BASICS_DEFAULT_FIELDS = {
    "name": {"show": True, "label": False},
    "title": {"show": True, "label": True},
    "city": {"show": False, "label": True},
    "email": {"show": True, "label": True},
    "phone": {"show": True, "label": True},
    "age": {"show": False, "label": True},
    "years": {"show": False, "label": True},
    "website": {"show": False, "label": True},
}


def _text(value) -> str:
    """把可选文本安全转成字符串；None、数字等非字符串不参与渲染。"""
    return value.strip() if isinstance(value, str) else ""


# 富文本输入只允许这些基础标签；模板用 Jinja 自动转义，只有白名单标签被重新放行。
_RICH_TAG_RE = re.compile(r"</?(?:b|strong|i|em|u|ul|ol|li|br|p|div)\b", re.I)


def _rich_text(value) -> Markup:
    """把编辑器 HTML 收敛成安全子集，供模板以 Markup 原样输出。

    为什么不在前端直接信任 innerHTML：模板/预览/DOCX 共用投影，服务端必须做最后
    一道白名单；只保留加粗/斜体/下划线/列表/换行/段落，去掉全部属性与脚本。
    旧数据是纯文本：先转义再把换行变成 <br>，与之前显示一致。
    """
    text = _text(value)
    if not text:
        return Markup("")
    if not _RICH_TAG_RE.search(text):
        return html_escape(text).replace("\n", Markup("<br>"))
    pieces: list[str] = []
    position = 0
    for match in re.finditer(r"<[^>]*>", text):
        pieces.append(html_escape(text[position:match.start()]))
        tag = match.group(0)
        normalized = re.fullmatch(r"<\s*(/?)\s*(b|strong|i|em|u|ul|ol|li|br|p|div)\s*/?\s*>", tag, re.I)
        if normalized:
            close, name = bool(normalized.group(1)), normalized.group(2).lower()
            if name == "br":
                pieces.append("<br>")
            elif name in ("b", "strong"):
                pieces.append("</b>" if close else "<b>")
            elif name in ("i", "em"):
                pieces.append("</i>" if close else "<i>")
            elif name == "u":
                pieces.append("</u>" if close else "<u>")
            else:
                pieces.append(f"</{name}>" if close else f"<{name}>")
        position = match.end()
    pieces.append(html_escape(text[position:]))
    return Markup("".join(pieces))


def _bullets(data: dict) -> list[str]:
    """把条目的 bullets 归一为字符串列表：支持 list、单字符串、text 字段。"""
    raw = data.get("bullets")
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    text = _text(data.get("text")) or _text(data.get("content")) or _text(data.get("description"))
    return [text] if text else []


def _split_tags(raw) -> list[str]:
    """技能支持 list 或 “、/，/,/;” 分隔的字符串，统一成标签列表。"""
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str):
        for sep in ("、", "，", ",", ";", "；"):
            raw = raw.replace(sep, "|")
        return [part.strip() for part in raw.split("|") if part.strip()]
    return []


def _photo(data: dict) -> tuple[str, str]:
    """返回 (photo, photo_shape)。

    照片不合规（前缀不对/超长）时返回空字符串，而不是抛错：照片是可选装饰，
    丢照片不能阻断预览或导出；形状只认 rect/round，其它值回落 rect。
    """
    raw = data.get("photo")
    photo = raw.strip() if isinstance(raw, str) else ""
    if not photo.startswith(PHOTO_PREFIXES) or len(photo) > PHOTO_MAX_CHARS:
        photo = ""
    photo_shape = "round" if data.get("photo_shape") == "round" else "rect"
    return photo, photo_shape


def _field_flags(raw) -> dict[str, tuple[bool, bool]]:
    """把 basics.fields 收敛成 {字段: (show, label)}；缺省/类型非法回落契约默认值。

    为什么逐字段兜底：fields 来自前端 JSON，可能缺键、写字符串 "false" 或塞对象，
    直接 `bool()` 会让 "false" 变 True；这里只认真正的布尔值，其余回默认。
    """
    raw = raw if isinstance(raw, dict) else {}
    flags: dict[str, tuple[bool, bool]] = {}
    for key in BASICS_FIELDS:
        default = BASICS_DEFAULT_FIELDS[key]
        entry = raw.get(key)
        entry = entry if isinstance(entry, dict) else {}
        show = entry.get("show", default["show"])
        label = entry.get("label", default["label"])
        flags[key] = (
            show if isinstance(show, bool) else default["show"],
            label if isinstance(label, bool) else default["label"],
        )
    # 姓名始终展示：模板的 h1 就是姓名，隐藏它等于渲染一张无主简历（契约 §1.1）。
    flags["name"] = (True, flags["name"][1])
    return flags


def _project_basics(data: dict) -> dict:
    """把一条 basics 条目投影成模板消费的 name/title/contact/photo。

    contact 按 BASICS_CONTACT_ORDER 拼接：字段 show=false 或值为空就跳过，
    label=true 输出「标签：值」，分隔符 " · "；字段全隐藏时 contact 为空。
    title 不参与 contact：模板已有独立副标题槽，拼进去会重复（契约 §2 与示例统一）。
    title 隐藏时把 contact 挪进 title、contact 置空：现有模板用
    `{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}`
    拼副标题，直接清空 title 会留下孤立的「 · 」；这是投影层兼容（契约 §2），
    不是模板行为，改模板会让 6 套模板同时漂移。
    """
    values = {key: _text(data.get(key)) for key in BASICS_FIELDS}
    flags = _field_flags(data.get("fields"))
    parts = []
    for key in BASICS_CONTACT_ORDER:
        show, label = flags[key]
        if not show or not values[key]:
            continue
        parts.append(f"{BASICS_LABELS[key]}：{values[key]}" if label else values[key])
    contact = " · ".join(parts)
    title = values["title"] if flags["title"][0] else ""
    if not flags["title"][0]:
        title, contact = contact, ""
    photo, photo_shape = _photo(data)
    return {
        "name": values["name"],
        "title": title,
        "contact": contact,
        "summary": _text(data.get("summary")),
        "photo": photo,
        "photo_shape": photo_shape,
    }


def _color(value, default: str) -> str:
    """颜色只接受 #rrggbb；非法值回落默认，避免把任意字符串拼进 CSS。"""
    text = value.strip() if isinstance(value, str) else ""
    return text if _COLOR_PATTERN.match(text) else default


def _layout(items) -> dict:
    """把第一条 layout 条目规范成模板可直接遍历的结构。

    兜底规则（契约 §1.1，不能信任前端）：
    - section_order 只保留白名单 key、去重、按默认顺序补齐缺失项；
    - section_titles 只覆盖白名单 key 且非空字符串；
    - 颜色非法回落，line_width 收敛到 0–3，show_lines 与 line_width=0 等价；
    - 只认第一条 layout 条目，后续同类型条目忽略。
    """
    raw = {}
    for item in items:
        if item.item_type == "layout" and isinstance(item.data, dict):
            raw = item.data
            break

    order: list[str] = []
    raw_order = raw.get("section_order")
    if isinstance(raw_order, list):
        for key in raw_order:
            if isinstance(key, str) and key in LAYOUT_SECTION_KEYS and key not in order:
                order.append(key)
    order.extend(key for key in LAYOUT_SECTION_KEYS if key not in order)

    titles = dict(DEFAULT_SECTION_TITLES)
    raw_titles = raw.get("section_titles")
    if isinstance(raw_titles, dict):
        for key, value in raw_titles.items():
            if key in LAYOUT_SECTION_KEYS and _text(value):
                titles[key] = _text(value)

    try:
        line_width = int(raw.get("line_width", DEFAULT_LINE_WIDTH))
    except (TypeError, ValueError):
        line_width = DEFAULT_LINE_WIDTH
    if not 0 <= line_width <= 3:
        line_width = DEFAULT_LINE_WIDTH
    show_lines = raw.get("show_lines", True)
    if not isinstance(show_lines, bool):
        show_lines = True
    # line_width=0 与 show_lines=false 同义：都表示不画分隔线，模板只判断 show_lines。
    show_lines = show_lines and line_width > 0

    return {
        "sections": [{"key": key, "title": titles[key]} for key in order],
        "title_color": _color(raw.get("title_color"), DEFAULT_TITLE_COLOR),
        "line_color": _color(raw.get("line_color"), DEFAULT_LINE_COLOR),
        "line_width": line_width,
        "show_lines": show_lines,
    }


def project_items(items) -> dict:
    """把条目序列投影为 basics/sections/layout；不读取版本、不校验状态。

    为什么单独抽出来：实时预览（POST preview-html）要渲染“还没保存”的请求体条目，
    投影逻辑必须与已保存版本共用一份，否则预览和 PDF 会漂移（契约 §3）。
    items 既可以是 ORM 条目，也可以是请求体 ItemIn，只读取 item_type/data/visible。

    投影规则：basics 走 _project_basics（contact 由字段配置拼出）；
    summary/experience/projects/education/skills/honors 按 item_type 分组；
    layout 是版式设置，不属于事实，但同样要兜底；缺失模块返回空列表，
    不编造占位内容；不可见条目不参与投影。
    """
    basics = {"name": "", "title": "", "contact": "", "summary": "", "photo": "", "photo_shape": "rect"}
    basics_done = False
    sections = {
        "summary": "",
        "experience": [],
        "projects": [],
        "education": [],
        "skills": [],
        "honors": [],
    }
    visible_items = [item for item in items if item.visible]

    for item in visible_items:
        data = item.data or {}
        kind = item.item_type
        if kind == "basics":
            # 只认第一条 basics：编辑器只会生成一条，多条属于脏数据；取第一条结果
            # 确定，避免“姓名来自 A、联系方式来自 B”的半混合投影。
            if not basics_done:
                basics.update(_project_basics(data))
                basics_done = True
        elif kind == "summary":
            sections["summary"] = _rich_text(data.get("text") or data.get("content"))
        elif kind == "experience":
            sections["experience"].append({
                "title": _text(data.get("title")) or _text(data.get("role")),
                "organization": _text(data.get("organization")) or _text(data.get("company")),
                "period": _text(data.get("period")) or _text(data.get("date")),
                "bullets": [_rich_text(item) for item in _bullets(data)],
            })
        elif kind == "project":
            sections["projects"].append({
                "name": _text(data.get("name")) or _text(data.get("title")),
                "period": _text(data.get("period")) or _text(data.get("date")),
                "tech": "、".join(_split_tags(data.get("tech") or data.get("technologies"))),
                "bullets": [_rich_text(item) for item in _bullets(data)],
            })
        elif kind == "education":
            sections["education"].append({
                "school": _text(data.get("school")) or _text(data.get("organization")),
                "degree": _text(data.get("degree")),
                "major": _text(data.get("major")),
                "period": _text(data.get("period")) or _text(data.get("date")),
            })
        elif kind in {"skill", "skills"}:
            sections["skills"].extend(_split_tags(data.get("skills") or data.get("text") or data.get("name")))
        elif kind == "honor":
            sections["honors"].append({
                "title": _text(data.get("title")),
                "description": _rich_text(data.get("description") or data.get("text")),
                "period": _text(data.get("period")) or _text(data.get("date")),
            })
        # 其它 item_type 不进入模板：宁可少渲染，也不把未知 JSON 塞进 PDF。

    if not sections["summary"]:
        sections["summary"] = basics["summary"]

    return {"basics": basics, "sections": sections, "layout": _layout(items)}


def project_resume(version: ResumeVersion, allow_draft: bool = False, items=None) -> dict:
    """把简历版本投影为模板可消费的 dict（含 meta）。

    allow_draft=True 只用于 HTML 预览：编辑器需要边改边看，预览是只读投影，
    不改变草稿状态；默认 False 时 draft 直接拒绝，PDF/DOCX 走这条路径。
    items 是可选条目覆盖：实时预览传入请求体里尚未保存的条目，缺省读版本自己的
    条目。覆盖只影响本次投影，不写库、不改变 revision（契约 §3）。
    """
    if not allow_draft and version.status != "confirmed":
        raise ValueError("confirmed_version_required")
    context = project_items(version.items if items is None else items)
    context["meta"] = {"version_id": version.id, "revision": version.revision, "title": version.title}
    return context


def list_published_templates(db: Session) -> list[dict]:
    """列出每个模板的最新已发布版本，供文档工作室选择；模板不区分 owner（内置全局）。

    为什么每个模板只取最新版本：同一模板可以有多版（旧版保留给历史文档复现），
    但选择器只应展示当前可用的一版，否则同一模板会出现多张卡片。
    排序沿用“模板创建时间 → 模板 ID”，保证当前 9 条顺序稳定（迁移里的固定 ID/时间）。
    """
    rows = (
        db.query(TemplateVersion, Template)
        .join(Template, Template.id == TemplateVersion.template_id)
        .filter(TemplateVersion.published.is_(True))
        .order_by(Template.created_at, Template.id, TemplateVersion.number.desc())
        .all()
    )
    latest: dict[str, dict] = {}
    for version, template in rows:
        latest.setdefault(
            template.id,
            {
                "template_id": template.id,
                "name": template.name,
                "description": template.description or "",
                "version_id": version.id,
                "number": version.number,
                "layout": version.layout,
            },
        )
    return list(latest.values())


def create_document(db: Session, owner: str, version_id: str, template_version_id: str, options: dict | None = None) -> Document:
    """创建 queued 文档记录；真正的渲染由 Worker 异步完成（Step 5a-2）。

    校验顺序：归属/存在 → confirmed → 模板已发布。先校验再落库，避免为非法
    请求留下孤儿 documents 行；draft 版本永远不能生成 PDF。
    options 原样保存（含 margin_mm 等版式参数），由渲染器统一收敛取值。
    """
    version = active_resume_version(db, owner, version_id)
    if version.status != "confirmed":
        raise ValueError("confirmed_version_required")
    template_version = db.query(TemplateVersion).filter_by(id=template_version_id).first()
    if template_version is None:
        raise ValueError("template_not_found")
    if not template_version.published:
        raise ValueError("template_not_published")

    document = Document(
        owner_id=owner,
        resume_version_id=version_id,
        template_version_id=template_version_id,
        status="queued",
        options=options or {},
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def get_document(db: Session, owner: str, document_id: str) -> Document | None:
    """按归属读取文档；不存在的文档对调用方等价于 404。"""
    return db.query(Document).filter_by(id=document_id, owner_id=owner).first()
