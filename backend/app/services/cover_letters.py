"""求职信服务（V1.5 FUT-11）：确定性模板起草 + 用户编辑。

边界：
- 只读取 confirmed 的简历/岗位版本，不调用 Dify、不做语义推断，也不补写简历里
  没有的经历；“无事实可写”时仍输出问候/申请/结尾段，保证用户有可编辑的骨架；
- 每个段落用 source_item_ids / source_requirement_ids 指回真实数据库行，
  前端可逐句追溯，测试也据此断言“不编造”；
- 只创建 draft，不提供 confirmed 入口：模板输出只是候选，正式内容由用户自己确认。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.integrations.dify import AI_FALLBACK, configured_client, workflow_configured
from app.models import Application, CoverLetter, JobRequirement, ResumeItem, ResumeVersion
from app.schemas.dify_content import CoverAIOut
from app.services.content_audit import audit_content
from app.services.ai import _sanitize
from app.services.job_versions import active_job_version
from app.services.resumes import active_resume_version

COVER_WORKFLOW = "cover_v1"
# 能写成事实句的条目类型；basics 只用于署名/自我介绍，其余未知类型一律跳过，
# 宁可少写一句，也不把未知 JSON 当成经历。
_FACT_TYPES = {"experience", "project", "projects", "education", "skill", "skills", "summary"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _text(value) -> str:
    """只接受字符串并去空白；None/数字等非文本不进入求职信。"""
    return value.strip() if isinstance(value, str) else ""


def _sentence(text: str) -> str:
    """补全中文句号；空文本返回空串，调用方据此跳过该条目。"""
    text = (text or "").strip()
    if not text:
        return ""
    return text if text[-1] in "。！？.!?；;" else f"{text}。"


def _bullets(data: dict) -> list[str]:
    """把条目 bullets 归一为字符串列表，兼容 list/字符串/text 字段。"""
    raw = data.get("bullets")
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    text = _text(data.get("text")) or _text(data.get("content"))
    return [text] if text else []


def _tags(raw) -> list[str]:
    """技能支持 list 或中英文分隔符字符串，统一成标签列表。"""
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str):
        for sep in ("、", "，", ",", ";", "；"):
            raw = raw.replace(sep, "|")
        return [part.strip() for part in raw.split("|") if part.strip()]
    return []


def _fact_line(item: ResumeItem) -> str:
    """把一条可见简历条目转成一句事实陈述；只复述条目里已有的字段。

    不做“能力强/经验丰富”等评价性扩写：评价无法从条目推出，容易变成编造。
    """
    data = item.data or {}
    kind = item.item_type
    if kind == "experience":
        role = _text(data.get("title")) or _text(data.get("role"))
        org = _text(data.get("organization")) or _text(data.get("company"))
        bullets = _bullets(data)
        if org and role:
            lead = f"在{org}担任{role}"
        elif org:
            lead = f"在{org}"
        elif role:
            lead = f"担任{role}"
        else:
            lead = ""
        if bullets:
            return _sentence(f"{lead}期间，{bullets[0]}" if lead else bullets[0])
        return _sentence(lead)
    if kind in {"project", "projects"}:
        name = _text(data.get("name")) or _text(data.get("title"))
        bullets = _bullets(data)
        lead = f"我参与过项目「{name}」" if name else ""
        if bullets:
            return _sentence(f"{lead}，{bullets[0]}" if lead else bullets[0])
        return _sentence(lead)
    if kind == "education":
        parts = [_text(data.get(key)) for key in ("school", "organization", "degree", "major")]
        parts = [part for part in parts if part]
        return _sentence(f"我的教育背景：{'、'.join(parts)}" if parts else "")
    if kind in {"skill", "skills"}:
        tags = _tags(data.get("skills") or data.get("text") or data.get("name"))
        return _sentence(f"我的技能包括：{'、'.join(tags)}" if tags else "")
    if kind == "summary":
        return _sentence(_text(data.get("text")) or _text(data.get("content")))
    return ""


def _paragraph(text: str, item_ids: list[str] | None = None, requirement_ids: list[str] | None = None) -> dict:
    """段落结构统一在服务层构造，保证 content 与 paragraphs 永远同源。"""
    return {
        "text": text,
        "source_item_ids": item_ids or [],
        "source_requirement_ids": requirement_ids or [],
    }


def _name_and_item(visible: list[ResumeItem]) -> tuple[str, str | None]:
    """取 basics 里的姓名与对应条目 ID；姓名只用于自我介绍，不改写事实。"""
    for item in visible:
        if item.item_type == "basics":
            name = _text((item.data or {}).get("name"))
            if name:
                return name, item.id
    return "", None


def _fact_paragraphs(visible: list[ResumeItem]) -> list[dict]:
    """按条目顺序最多取 4 条事实，2 条一段，最多两段，避免把简历全文搬进来。"""
    facts: list[tuple[str, str]] = []
    for item in visible:
        if item.item_type not in _FACT_TYPES:
            continue
        line = _fact_line(item)
        if line:
            facts.append((line, item.id))
    paragraphs = []
    for start in (0, 2):
        chunk = facts[start:start + 2]
        if chunk:
            paragraphs.append(_paragraph("".join(line for line, _ in chunk), [item_id for _, item_id in chunk]))
    return paragraphs


def _requirement_paragraph(job_version) -> dict | None:
    """取最多两条要求（必需优先、权重高优先），只表达“重点准备”的意图。

    为什么不写“我已满足该要求”：模板无法证明匹配，写出来就是编造；把判断留给
    用户和后续匹配报告，这里只引用要求 ID 与原文。
    """
    requirements = sorted(
        (row for row in job_version.requirements if _text(row.text)),
        key=lambda row: (0 if row.required else 1, -row.weight, row.position),
    )[:2]
    if not requirements:
        return None
    quoted = "、".join(f"「{_text(row.text)}」" for row in requirements)
    return _paragraph(
        f"我认真阅读了岗位说明，其中{quoted}是我重点准备的方向。",
        requirement_ids=[row.id for row in requirements],
    )


def _deterministic_paragraphs(visible: list[ResumeItem], job_version, job_title: str) -> list[dict]:
    """现有模板生成：只复述 confirmed 条目与岗位要求，作为 Dify 不可用时的兜底。"""
    name, name_item_id = _name_and_item(visible)
    greeting = _paragraph("尊敬的招聘负责人：")
    intro = (
        f"我是{name}，写信申请贵单位的「{job_title}」岗位，希望有机会参与后续沟通。"
        if name else
        f"我写信申请贵单位的「{job_title}」岗位，希望有机会参与后续沟通。"
    )
    paragraphs = [greeting, _paragraph(intro, [name_item_id] if name_item_id else [])]

    requirement = _requirement_paragraph(job_version)
    facts = _fact_paragraphs(visible)
    # 总段数上限 5：有要求段时事实只保留一段；无要求时最多两段事实。
    paragraphs.extend(facts[:1] if requirement else facts)
    if requirement:
        paragraphs.append(requirement)
    paragraphs.append(_paragraph("感谢您抽出时间阅读。期待有机会进一步沟通，并补充您需要的信息。"))
    return paragraphs


def _dify_inputs(resume_version, job_version, visible: list[ResumeItem], job_title: str) -> dict:
    """构造 A10 Start 输入：resume/job 都是对象，不是裸数组。

    发送前用 _sanitize 去掉邮箱/电话等联系方式字段；姓名仍保留，因为求职信需要
    自我介绍，且用户在投递里已经选择了这条简历版本。
    """
    return {
        "resume": {
            "version_id": resume_version.id,
            "items": [
                {"id": item.id, "type": item.item_type, "data": _sanitize(item.data or {})}
                for item in visible
            ],
        },
        "job": {
            "version_id": job_version.id,
            "title": job_title,
            "requirements": [
                {
                    "id": requirement.id,
                    "text": requirement.text,
                    "category": requirement.category,
                    "required": requirement.required,
                    "weight": requirement.weight,
                }
                for requirement in job_version.requirements
            ],
        },
        "instruction": "只根据 resume 与 job 中已有事实起草求职信；不得编造经历、动机或数字；段落用中文；所有来源 ID 必须来自输入。",
    }


def _dify_paragraphs(resume_version, job_version, visible: list[ResumeItem], job_title: str, client) -> tuple[list[dict], list[str]]:
    """调用 cover_v1 并校验严格 Schema 与来源 ID；任何越界都抛错交给上层 fallback。"""
    result = client.run(COVER_WORKFLOW, _dify_inputs(resume_version, job_version, visible, job_title))
    output = CoverAIOut.model_validate(result)
    # 只允许引用本次实际发送的可见条目；隐藏条目不应出现在 AI 输出里。
    item_ids = {item.id for item in visible}
    requirement_ids = {requirement.id for requirement in job_version.requirements}
    paragraphs = []
    for paragraph in output.paragraphs:
        if any(item_id not in item_ids for item_id in paragraph.source_item_ids) or any(
            requirement_id not in requirement_ids for requirement_id in paragraph.source_requirement_ids
        ):
            # 来源必须来自该投递固定引用的版本，跨版本/伪造 ID 一律拒绝。
            raise ValueError("invalid_paragraph_source")
        paragraphs.append(_paragraph(paragraph.text, paragraph.source_item_ids, paragraph.source_requirement_ids))
    return paragraphs, output.caveats


def serialize_cover_letter(row: CoverLetter) -> dict:
    """API 输出：正文 + 逐段来源，不返回 owner 等内部字段。

    warnings 只在本次生成时存在（未持久化）：模板 fallback 标 ai_fallback，
    Dify 成功时带模型的 caveats，历史读取时为空列表。
    """
    return {
        "id": row.id,
        "application_id": row.application_id,
        "job_version_id": row.job_version_id,
        "resume_version_id": row.resume_version_id,
        "title": row.title,
        "content": row.content,
        "paragraphs": row.paragraphs or [],
        "status": row.status,
        "warnings": getattr(row, "ai_warnings", None) or [],
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def export_cover_letter_markdown(row: CoverLetter) -> str:
    """导出用户可读的 Markdown；附段落来源 ID，方便回溯但不下发 owner 等内部字段。"""
    lines = [f"# {row.title}", "", row.content, "", "## 段落来源"]
    for index, paragraph in enumerate(row.paragraphs or [], start=1):
        item_ids = ", ".join(paragraph.get("source_item_ids") or []) or "无"
        req_ids = ", ".join(paragraph.get("source_requirement_ids") or []) or "无"
        lines.append(f"- 第 {index} 段：条目 {item_ids}；要求 {req_ids}")
    return "\n".join(lines) + "\n"


def generate_cover_letter(db: Session, owner: str, application_id: str, client=None) -> CoverLetter:
    """按投递固定引用的版本生成 draft 求职信。

    校验顺序：投递归属 → 两个版本归属/未进回收站 → 简历 confirmed → 岗位 confirmed。
    任何一步失败都不落库，避免留下半成品草稿；通过后每次调用都新增一条历史，
    允许用户保留多版措辞，列表按创建时间倒序取最新。

    cover workflow 四要素齐全时优先调 Dify（client 仅供测试注入）；Dify 未配置、
    超时、Schema 失败或来源 ID 越界都回退到模板生成，不阻断用户，并在 warnings
    里标 ai_fallback。AI 输出仍然只是 draft，不写 confirmed、不改匹配结论。
    """
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    # active_* 会同时校验父对象未进回收站；这里把错误码收敛成本模块的固定契约。
    try:
        resume_version = active_resume_version(db, owner, application.resume_version_id)
    except ValueError:
        raise ValueError("version_not_found")
    try:
        job_version = active_job_version(db, owner, application.job_version_id)
    except ValueError:
        raise ValueError("job_version_not_found")
    if resume_version.status != "confirmed":
        raise ValueError("confirmed_version_required")
    if job_version.status != "confirmed":
        raise ValueError("job_version_not_confirmed")

    visible = [item for item in resume_version.items if item.visible]
    job_title = _text(job_version.title) or _text(job_version.job.title) or "该岗位"

    warnings: list[str] = []
    paragraphs = None
    if workflow_configured(COVER_WORKFLOW):
        try:
            paragraphs, caveats = _dify_paragraphs(resume_version, job_version, visible, job_title, client or configured_client())
            audit_status, audit_messages = audit_content(
                "cover_letter",
                paragraphs,
                {"item_ids": [item.id for item in visible], "requirement_ids": [requirement.id for requirement in job_version.requirements]},
                client=client,
            )
            if audit_status == "blocked":
                paragraphs = None
                warnings.extend(audit_messages)
            else:
                warnings.extend(caveats)
                if audit_status == "warning":
                    warnings.extend(audit_messages)
        except Exception:
            # 任何 Dify 调用/校验失败都不能阻断生成：保持用户可编辑的模板骨架。
            paragraphs = None
    if paragraphs is None:
        paragraphs = _deterministic_paragraphs(visible, job_version, job_title)
        warnings.append(AI_FALLBACK)

    content = "\n\n".join(paragraph["text"] for paragraph in paragraphs)
    row = CoverLetter(
        owner_id=owner,
        application_id=application.id,
        job_version_id=application.job_version_id,
        resume_version_id=application.resume_version_id,
        title=f"{job_title} 求职信",
        content=content,
        paragraphs=paragraphs,
        status="draft",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    # 非列属性只用于本次响应提示，不落库；历史读取时 warnings 为空。
    row.ai_warnings = warnings
    return row


def list_cover_letters(db: Session, owner: str, application_id: str) -> list[CoverLetter]:
    """某条投递的求职信历史，最新在前；投递不存在/越权统一 application_not_found。"""
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    return (
        db.query(CoverLetter)
        .filter_by(owner_id=owner, application_id=application_id)
        .order_by(CoverLetter.created_at.desc(), CoverLetter.id.desc())
        .all()
    )


def get_cover_letter(db: Session, owner: str, cover_letter_id: str) -> CoverLetter | None:
    """按 owner 读取；不存在与越权都返回 None，由路由统一 404。"""
    return db.query(CoverLetter).filter_by(id=cover_letter_id, owner_id=owner).first()


def _validate_paragraph_sources(db: Session, owner: str, row: CoverLetter, paragraphs: list[dict]) -> None:
    """段落来源必须来自该投递固定引用的版本，防止跨投递/跨 owner 伪造引用。

    为什么重新读 application 而不是信任 cover_letters 上的冗余版本 ID：
    投递是版本归属的权威来源，按它校验才能保证“来源属于这条投递”。
    """
    application = db.query(Application).filter_by(id=row.application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    item_ids = {
        item_id for (item_id,) in
        db.query(ResumeItem.id).filter(ResumeItem.version_id == application.resume_version_id).all()
    }
    requirement_ids = {
        requirement_id for (requirement_id,) in
        db.query(JobRequirement.id).filter(JobRequirement.job_version_id == application.job_version_id).all()
    }
    for paragraph in paragraphs:
        for source_id in paragraph.get("source_item_ids", []):
            if source_id not in item_ids:
                raise ValueError("invalid_paragraph_source")
        for source_id in paragraph.get("source_requirement_ids", []):
            if source_id not in requirement_ids:
                raise ValueError("invalid_paragraph_source")


def update_cover_letter(
    db: Session,
    owner: str,
    cover_letter_id: str,
    title: str | None = None,
    content: str | None = None,
    paragraphs: list[dict] | None = None,
) -> CoverLetter:
    """编辑 draft 的标题/全文/段落；非 draft 一律拒绝。

    content 与 paragraphs 可分开提交：只传段落时按段落重排全文，保持两者一致；
    只传全文时保留来源不动，允许用户直接改写整篇措辞而不丢追溯信息。
    当前版本不提供 confirmed，因此不存在“确认后不可变”的分支。
    """
    row = get_cover_letter(db, owner, cover_letter_id)
    if row is None:
        raise ValueError("cover_letter_not_found")
    if row.status != "draft":
        raise ValueError("cover_letter_not_draft")
    if paragraphs is not None:
        _validate_paragraph_sources(db, owner, row, paragraphs)
        row.paragraphs = paragraphs
        if content is None:
            row.content = "\n\n".join(paragraph["text"] for paragraph in paragraphs)
    if title is not None:
        row.title = title
    if content is not None:
        row.content = content
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return row
