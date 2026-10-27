"""PDF 渲染：Jinja2 模板 + Playwright Chromium/Edge。

安全边界（docs/02 §11.3）：禁用 JS、拦截所有网络请求、限制 HTML 大小、
单次渲染超时；只接受 confirmed 简历版本。浏览器启动按
bundled chromium → 系统 Edge → 系统 Chrome 回退：受限网络下 Playwright
自带的 Chromium 可能无法下载，但系统 Edge/Chrome 同为 Chromium 内核，
渲染结果一致；具体用了哪个通道会记录在渲染结果里，便于排查分页差异。
"""
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from jinja2 import Environment, select_autoescape
from playwright.sync_api import sync_playwright
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Document, File, ResumeVersion, TemplateVersion
from app.services.documents import project_resume

# HTML 大小上限：模板 + 简历数据都应远小于该值；超过直接拒绝，避免渲染进程被拖垮。
MAX_HTML_BYTES = 2 * 1024 * 1024
PDF_TIMEOUT_MS = 60_000

_env = Environment(autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)


FONT_FAMILIES = {
    "Microsoft YaHei": '"Microsoft YaHei", "SimSun", sans-serif',
    "SimSun": '"SimSun", "Microsoft YaHei", serif',
    "KaiTi": '"KaiTi", "Microsoft YaHei", serif',
}


def _render_options(options: dict | None) -> tuple[str, int]:
    """把版式参数收敛为 CSS/页边距；非法值回落默认，避免用户输入影响渲染稳定性。"""
    options = options if isinstance(options, dict) else {}
    try:
        font_size = float(options.get("font_size", 10.5))
    except (TypeError, ValueError):
        font_size = 10.5
    font_size = min(13.0, max(9.0, font_size))
    try:
        margin_mm = int(options.get("margin_mm", 16))
    except (TypeError, ValueError):
        margin_mm = 16
    margin_mm = min(24, max(10, margin_mm))
    # 字体只接受白名单，避免把任意字符串拼进 CSS。
    font_family = FONT_FAMILIES.get(str(options.get("font_family") or ""), FONT_FAMILIES["Microsoft YaHei"])
    try:
        line_height = float(options.get("line_height", 1.55))
    except (TypeError, ValueError):
        line_height = 1.55
    line_height = min(1.9, max(1.3, line_height))
    return f"body{{font-family:{font_family}!important;font-size:{font_size}pt;line-height:{line_height}}}", margin_mm


def render_html(version: ResumeVersion, template_version: TemplateVersion, options: dict | None = None) -> str:
    """把 confirmed 版本投影后套用模板；数据由 Jinja 自动转义，防止简历文本注入 HTML。"""
    template = _env.from_string(template_version.html)
    context = project_resume(version)
    context["css"] = template_version.css
    html = template.render(**context)
    # options 只覆盖正文字号/页边距；不改模板结构，保证同一模板版本可复现不同版式。
    options_css, _margin = _render_options(options)
    html = html.replace("</head>", f"<style>{options_css}</style></head>", 1)
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("document_too_large")
    return html


def _launch_browser(playwright):
    """按可用性选择浏览器；返回 (browser, channel_name)。"""
    for channel in ("msedge", "chrome"):
        try:
            return playwright.chromium.launch(headless=True, channel=channel), channel
        except Exception:
            continue
    return playwright.chromium.launch(headless=True), "bundled-chromium"


def html_to_pdf(html: str, margin_mm: int = 16) -> tuple[bytes, int, str]:
    """渲染 HTML 为 A4 PDF，返回 (bytes, 页数, 浏览器通道)。

    JS 关闭 + 路由只放行 file/data/about：模板与数据都不允许执行脚本或访问网络。
    """
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("document_too_large")
    aborted = []

    with sync_playwright() as playwright:
        browser, channel = _launch_browser(playwright)
        try:
            context = browser.new_context(java_script_enabled=False)
            page = context.new_page()

            def route_handler(route):
                url = route.request.url
                if url.startswith(("file://", "data:", "about:")):
                    route.continue_()
                else:
                    aborted.append(url)
                    route.abort()

            page.route("**/*", route_handler)
            page.set_content(html, wait_until="load", timeout=PDF_TIMEOUT_MS)
            margin = f"{margin_mm}mm"
            data = page.pdf(
                format="A4",
                print_background=True,
                margin={"top": margin, "bottom": margin, "left": margin, "right": margin},
            )
        finally:
            browser.close()

    pages = len(re.findall(rb"/Type\s*/Page[^s]", data))
    return data, pages, channel


def _store_pdf(db: Session, owner: str, title: str, data: bytes) -> File:
    """写入存储并登记 files 行；存储键随机生成，下载只能通过文档授权接口。"""
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    key = f"{uuid4().hex}.pdf"
    target = settings.storage_dir / key
    target.write_bytes(data)
    row = File(
        owner_id=owner,
        storage_key=key,
        filename=f"{(title or 'resume').strip() or 'resume'}.pdf",
        mime_type="application/pdf",
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    db.add(row)
    db.flush()
    return row


def render_document(db: Session, document: Document) -> Document:
    """执行一次文档渲染：queued/rendering → ready；失败转 failed 并保留错误码。

    幂等：ready 文档直接返回，不重复生成（ready 后不可变）；rendering 视为
    并发冲突。这样 Worker 重试不会覆盖已有 PDF。
    """
    if document.status == "ready":
        return document
    if document.status == "rendering":
        raise ValueError("document_already_rendering")

    version = db.query(ResumeVersion).filter_by(id=document.resume_version_id, owner_id=document.owner_id).first()
    template_version = db.query(TemplateVersion).filter_by(id=document.template_version_id).first()
    if version is None:
        raise ValueError("version_not_found")
    if version.resume.deleted_at is not None:
        raise ValueError("resume_deleted")
    if template_version is None or not template_version.published:
        raise ValueError("template_not_published")

    document.status = "rendering"
    db.commit()
    try:
        options = document.options if isinstance(document.options, dict) else {}
        _css, margin_mm = _render_options(options)
        html = render_html(version, template_version, options)
        data, pages, _channel = html_to_pdf(html, margin_mm)
        file_row = _store_pdf(db, document.owner_id, version.title, data)
        document.file_id = file_row.id
        document.page_count = pages
        document.status = "ready"
        document.ready_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(document)
        return document
    except Exception:
        document.status = "failed"
        db.commit()
        raise


def render_preview(db: Session, owner: str, version_id: str, template_version_id: str, options: dict | None = None) -> tuple[bytes, int]:
    """预览：复用同一模板/投影/渲染器，但不写 documents/files，不产生历史记录。"""
    version = db.query(ResumeVersion).filter_by(id=version_id, owner_id=owner).first()
    if version is None:
        raise ValueError("version_not_found")
    if version.resume.deleted_at is not None:
        raise ValueError("resume_deleted")
    if version.status != "confirmed":
        raise ValueError("confirmed_version_required")
    template_version = db.query(TemplateVersion).filter_by(id=template_version_id).first()
    if template_version is None:
        raise ValueError("template_not_found")
    if not template_version.published:
        raise ValueError("template_not_published")
    options = options if isinstance(options, dict) else {}
    _css, margin_mm = _render_options(options)
    data, pages, _channel = html_to_pdf(render_html(version, template_version, options), margin_mm)
    return data, pages
