"""文档渲染的服务层：模板查询、简历投影、文档创建。

为什么把“简历 → 渲染 dict”的投影单独放这里：预览和 PDF 必须用同一份投影
（docs/02 §11.2），否则用户看到的和导出的会漂移；模板只负责排版，不再从
JSON 里猜字段。投影只读 confirmed 版本，不修改原条目，也不复制正文到
documents（历史可复现靠“版本 + 模板版本 + 文件”引用）。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Document, ResumeVersion, Template, TemplateVersion


def _text(value) -> str:
    """把可选文本安全转成字符串；None、数字等非字符串不参与渲染。"""
    return value.strip() if isinstance(value, str) else ""


def _bullets(data: dict) -> list[str]:
    """把条目的 bullets 归一为字符串列表：支持 list、单字符串、text 字段。"""
    raw = data.get("bullets")
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    text = _text(data.get("text")) or _text(data.get("content"))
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


def project_resume(version: ResumeVersion) -> dict:
    """把 confirmed 简历版本投影为模板可消费的 dict。

    投影规则：basics 取 name/title/city/email/phone；experience/projects/
    education/skills 按 item_type 分组；缺失模块返回空列表，不编造占位内容。
    draft 版本直接拒绝：PDF/预览都必须基于用户确认过的事实。
    """
    if version.status != "confirmed":
        raise ValueError("confirmed_version_required")

    basics = {"name": "", "title": "", "contact": "", "summary": ""}
    sections = {"summary": "", "experience": [], "projects": [], "education": [], "skills": []}
    visible_items = [item for item in version.items if item.visible]

    for item in visible_items:
        data = item.data or {}
        kind = item.item_type
        if kind == "basics":
            basics["name"] = _text(data.get("name")) or basics["name"]
            basics["title"] = _text(data.get("title")) or basics["title"]
            parts = [_text(data.get(key)) for key in ("city", "email", "phone")]
            basics["contact"] = " · ".join(part for part in parts if part)
            basics["summary"] = _text(data.get("summary")) or basics["summary"]
        elif kind == "summary":
            sections["summary"] = _text(data.get("text")) or _text(data.get("content"))
        elif kind == "experience":
            sections["experience"].append({
                "title": _text(data.get("title")) or _text(data.get("role")),
                "organization": _text(data.get("organization")) or _text(data.get("company")),
                "period": _text(data.get("period")) or _text(data.get("date")),
                "bullets": _bullets(data),
            })
        elif kind == "project":
            sections["projects"].append({
                "name": _text(data.get("name")) or _text(data.get("title")),
                "period": _text(data.get("period")) or _text(data.get("date")),
                "tech": "、".join(_split_tags(data.get("tech") or data.get("technologies"))),
                "bullets": _bullets(data),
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
        # 其它 item_type 不进入模板：宁可少渲染，也不把未知 JSON 塞进 PDF。

    if not sections["summary"]:
        sections["summary"] = basics["summary"]

    return {
        "basics": basics,
        "sections": sections,
        "meta": {"version_id": version.id, "revision": version.revision, "title": version.title},
    }


def list_published_templates(db: Session) -> list[dict]:
    """列出已发布模板版本，供文档工作室选择；模板不区分 owner（内置全局）。"""
    rows = (
        db.query(TemplateVersion, Template)
        .join(Template, Template.id == TemplateVersion.template_id)
        .filter(TemplateVersion.published.is_(True))
        .order_by(Template.created_at, TemplateVersion.number)
        .all()
    )
    return [
        {
            "template_id": template.id,
            "name": template.name,
            "description": template.description or "",
            "version_id": version.id,
            "number": version.number,
            "layout": version.layout,
        }
        for version, template in rows
    ]


def create_document(db: Session, owner: str, version_id: str, template_version_id: str, options: dict | None = None) -> Document:
    """创建 queued 文档记录；真正的渲染由 Worker 异步完成（Step 5a-2）。

    校验顺序：归属/存在 → confirmed → 模板已发布。先校验再落库，避免为非法
    请求留下孤儿 documents 行；draft 版本永远不能生成 PDF。
    """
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
