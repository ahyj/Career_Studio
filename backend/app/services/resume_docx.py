"""DOCX 导出：把同一份简历投影输出为通用单栏 Word 文档。

为什么先做“通用单栏”而不复刻 6 套版式：DOCX 的浮动图片/分栏能力与 HTML/CSS
差异很大，逐套复刻会产生两套需要同步维护的排版，且容易与 PDF 漂移；契约明确
限制本步只保证“内容完整 + 顺序正确 + 字体可控”，版式精修仍以 PDF 为准。

为什么复用 project_resume：预览/PDF/DOCX 必须消费同一份投影（docs/02 §11.2），
否则同一版本在不同导出物里字段顺序、模块顺序会不一致。DOCX 只接受 confirmed
版本（project_resume 默认 allow_draft=False），不会把草稿导出成正式文件。
"""
import base64
import re
from html import unescape
from io import BytesIO

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from app.models import ResumeVersion
from app.services.documents import project_resume

# 中文字体用微软雅黑：Word 默认主题字体会让中文回落到宋体，和 PDF 版式差异过大。
FONT_NAME = "微软雅黑"
BODY_FONT_SIZE = Pt(10.5)
NAME_FONT_SIZE = Pt(20)
HEADING_FONT_SIZE = Pt(12)
PHOTO_WIDTH = Mm(22)
PAGE_MARGIN = Mm(16)


def _apply_normal_font(document) -> None:
    """把正文字体固定为微软雅黑，并显式设置 eastAsia 槽位。

    只设 font.name 只影响西文（ascii/hAnsi），中文字符走 eastAsia 槽位，
    不设置就会回落到主题字体，导致中文与数字字体不一致。
    """
    style = document.styles["Normal"]
    style.font.name = FONT_NAME
    style.font.size = BODY_FONT_SIZE
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)


def _apply_page_setup(document) -> None:
    """A4 纸张 + 16mm 四周页边距，与 PDF 的默认版式对齐。"""
    section = document.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = PAGE_MARGIN
    section.bottom_margin = PAGE_MARGIN
    section.left_margin = PAGE_MARGIN
    section.right_margin = PAGE_MARGIN


def _add_heading(document, text: str, title_color: str) -> None:
    """模块小标题：颜色来自 layout.title_color，保证 DOCX 与 HTML 预览同一套配色。"""
    if not text:
        return
    paragraph = document.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = True
    run.font.size = HEADING_FONT_SIZE
    run.font.color.rgb = RGBColor.from_string(title_color.lstrip("#").upper())


def _add_photo(document, photo: str) -> None:
    """把 data URL 照片解码后嵌入文档。

    照片是装饰：base64 损坏或图片格式不受支持时静默跳过，绝不因此让导出失败。
    DOCX 不还原 photo_shape（圆角/方形），这是通用单栏版的已知限制。
    """
    _, _, payload = photo.partition(",")
    try:
        data = base64.b64decode(payload)
        if not data:
            return
        paragraph = document.add_paragraph()
        paragraph.add_run().add_picture(BytesIO(data), width=PHOTO_WIDTH)
    except Exception:
        return


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _plain(value) -> str:
    """DOCX 不渲染 HTML：把富文本标签去掉，保留文本与 <br> 换行。"""
    text = re.sub(r"<br\s*/?>", "\n", str(value or ""), flags=re.I)
    return unescape(_HTML_TAG_RE.sub("", text)).strip()


def _add_bullets(document, bullets: list[str]) -> None:
    for bullet in bullets:
        text = _plain(bullet)
        if text:
            document.add_paragraph(text, style="List Bullet")


def _add_summary(document, context: dict) -> None:
    text = _plain(context["sections"]["summary"])
    if text:
        document.add_paragraph(text)


def _add_experience(document, context: dict, title_color: str) -> None:
    for item in context["sections"]["experience"]:
        if item["organization"] or item["title"]:
            paragraph = document.add_paragraph()
            head = paragraph.add_run(item["organization"] or item["title"])
            head.bold = True
            if item["organization"] and item["title"]:
                paragraph.add_run(f" · {item['title']}")
            if item["period"]:
                paragraph.add_run(f"    {item['period']}")
        _add_bullets(document, item["bullets"])


def _add_projects(document, context: dict, title_color: str) -> None:
    for item in context["sections"]["projects"]:
        if item["name"]:
            paragraph = document.add_paragraph()
            paragraph.add_run(item["name"]).bold = True
            if item["period"]:
                paragraph.add_run(f"    {item['period']}")
        if item["tech"]:
            document.add_paragraph(item["tech"])
        _add_bullets(document, item["bullets"])


def _add_education(document, context: dict, title_color: str) -> None:
    for item in context["sections"]["education"]:
        if item["school"]:
            paragraph = document.add_paragraph()
            paragraph.add_run(item["school"]).bold = True
            if item["period"]:
                paragraph.add_run(f"    {item['period']}")
        line = " · ".join(part for part in (item["degree"], item["major"]) if part)
        if line:
            document.add_paragraph(line)


def _add_skills(document, context: dict, title_color: str) -> None:
    skills = context["sections"]["skills"]
    if skills:
        document.add_paragraph("、".join(skills))


def _add_honors(document, context: dict, title_color: str) -> None:
    for item in context["sections"]["honors"]:
        if item["title"]:
            paragraph = document.add_paragraph()
            paragraph.add_run(item["title"]).bold = True
            if item["period"]:
                paragraph.add_run(f"    {item['period']}")
        if item["description"]:
            document.add_paragraph(_plain(item["description"]))


# 模块是否有内容；空模块连小标题都不渲染，避免导出里出现只有标题的空小节。
_SECTION_PRESENT = {
    "summary": lambda context: bool(context["sections"]["summary"]),
    "experience": lambda context: bool(context["sections"]["experience"]),
    "projects": lambda context: bool(context["sections"]["projects"]),
    "education": lambda context: bool(context["sections"]["education"]),
    "skills": lambda context: bool(context["sections"]["skills"]),
    "honors": lambda context: bool(context["sections"]["honors"]),
}

# key → 模块渲染函数；顺序不在这里决定，由 layout.sections 决定。
# 统一 (document, context, title_color) 三参签名便于从表里直接调度；除小标题外
# 多数模块不需要 title_color，保留参数是为了不在调度处写特例。
_SECTION_RENDERERS = {
    "summary": lambda document, context, color: _add_summary(document, context),
    "experience": _add_experience,
    "projects": _add_projects,
    "education": _add_education,
    "skills": _add_skills,
    "honors": _add_honors,
}


def build_resume_docx(version: ResumeVersion) -> bytes:
    """导出通用单栏 DOCX，返回文件字节。

    内容顺序：姓名（大号）、求职意向、联系方式、照片 → 各模块按
    layout.section_order 渲染；小标题用 layout.title_color。draft 版本会
    在 project_resume 里被拒绝（confirmed_version_required）。
    """
    context = project_resume(version)
    basics = context["basics"]
    layout = context["layout"]
    title_color = layout["title_color"]

    document = DocxDocument()
    _apply_page_setup(document)
    _apply_normal_font(document)

    name = document.add_paragraph()
    name_run = name.add_run(basics["name"])
    name_run.bold = True
    name_run.font.size = NAME_FONT_SIZE
    if basics["title"]:
        document.add_paragraph(basics["title"])
    if basics["contact"]:
        document.add_paragraph(basics["contact"])
    if basics["photo"]:
        _add_photo(document, basics["photo"])

    for section in layout["sections"]:
        renderer = _SECTION_RENDERERS.get(section["key"])
        present = _SECTION_PRESENT.get(section["key"])
        if renderer is None or present is None or not present(context):
            continue
        _add_heading(document, section["title"], title_color)
        renderer(document, context, title_color)

    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()
