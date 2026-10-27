"""面试准备服务（V1.5 FUT-12）：优先可选 Dify A9，失败回退确定性模板。

边界：
- 只读取 confirmed 的简历/岗位版本；Dify 可用时调用 interview_v1，不可用/输出
  不合法时回退模板，不阻断用户；
- 每个问题用 evidence_ids 指回真实 resume_items/job_requirements，Dify 输出
  的来源 ID 必须属于该投递固定版本，否则整次输出作废并 fallback；
- 无事实依据的 STAR 字段留空，并用 need_fact=true 标出“需补事实”；
- weaknesses 只列事实缺口，不评价能力、不预测面试结果；
- 只创建 draft，不提供 confirmed 入口：输出只是候选，由用户自己练习/补充。
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.integrations.dify import AI_FALLBACK, configured_client, workflow_configured
from app.models import Application, InterviewPrep, JobRequirement, ResumeItem
from app.schemas.dify_content import InterviewAIOut
from app.services.content_audit import audit_content
from app.services.ai import _sanitize
from app.services.cover_letters import _bullets, _tags, _text
from app.services.job_versions import active_job_version
from app.services.resumes import active_resume_version

INTERVIEW_WORKFLOW = "interview_v1"

# 生成结果固定 5–8 个问题：少于 5 个用户没有练习价值，多于 8 个会稀释重点。
MIN_QUESTIONS = 5
MAX_QUESTIONS = 8
# 简历事实最多取 4 条、岗位要求最多取 2 条，其余名额用通用问题补齐，保证不超上限。
MAX_ITEM_QUESTIONS = 4
MAX_REQUIREMENT_QUESTIONS = 2


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _star(situation: str = "", task: str = "", action: str = "", result: str = "") -> dict:
    """STAR 结构统一在这里构造；空字段保留空串，前端据此显示“需补事实”。"""
    return {"situation": situation, "task": task, "action": action, "result": result}


def _question(text: str, evidence_ids: list[str], star: dict, need_fact: bool) -> dict:
    # 生成时直接给出用户可继续修改的初始标注：缺事实才标 need_fact，其余待标注。
    return {
        "question": text,
        "evidence_ids": evidence_ids,
        "star": star,
        "need_fact": need_fact,
        "practice_status": "need_fact" if need_fact else "todo",
    }


def _star_gap(label: str, star: dict) -> str | None:
    """按 STAR 四项里缺失的字段生成缺口说明；四项齐全才算不需要补事实。"""
    names = {"situation": "背景", "task": "任务", "action": "行动", "result": "结果/量化数据"}
    missing = [name for key, name in names.items() if not star[key]]
    if not missing:
        return None
    return f"「{label}」缺少{'、'.join(missing)}，需要补充真实细节。"


def _item_question(item: ResumeItem) -> tuple[dict, str | None] | None:
    """把一条可见简历条目转成一个面试问题 + 可选的事实缺口说明。

    只复述条目已有字段：没有 result 就留空并标记 need_fact，绝不替用户编结果。
    """
    data = item.data or {}
    kind = item.item_type
    if kind == "experience":
        role = _text(data.get("title")) or _text(data.get("role"))
        org = _text(data.get("organization")) or _text(data.get("company"))
        bullets = _bullets(data)
        situation = f"在{org}担任{role}" if org and role else (f"在{org}" if org else (f"担任{role}" if role else ""))
        task = _text(data.get("task"))
        action = bullets[0] if bullets else ""
        result = _text(data.get("result")) or _text(data.get("achievement"))
        label = " ".join(part for part in (org, role) if part) or "这段工作经历"
        text = f"请介绍你在{label}期间最有代表性的一段经历，并说明结果。" if label != "这段工作经历" else "请介绍一段你最有代表性的工作经历，并说明结果。"
        star = _star(situation=situation, task=task, action=action, result=result)
        gap = _star_gap(label, star)
        return _question(text, [item.id], star, bool(gap)), gap
    if kind in {"project", "projects"}:
        name = _text(data.get("name")) or _text(data.get("title"))
        bullets = _bullets(data)
        situation = f"项目「{name}」" if name else ""
        task = _text(data.get("task"))
        action = bullets[0] if bullets else ""
        result = _text(data.get("result")) or _text(data.get("achievement"))
        text = f"请介绍项目「{name}」中你负责的部分和结果。" if name else "请介绍一个你参与过的项目，并说明你负责的部分和结果。"
        label = f"项目「{name}」" if name else "这段项目经历"
        star = _star(situation=situation, task=task, action=action, result=result)
        gap = _star_gap(label, star)
        return _question(text, [item.id], star, bool(gap)), gap
    if kind in {"skill", "skills"}:
        tags = _tags(data.get("skills") or data.get("text") or data.get("name"))
        if not tags:
            return None
        quoted = "、".join(tags[:3])
        return _question(
            f"请举例说明你如何使用{quoted}解决实际问题。",
            [item.id],
            _star(situation=f"技能：{quoted}"),
            True,
        ), f"技能「{quoted}」缺少实际应用案例，需要补充真实经历。"
    if kind == "education":
        parts = [_text(data.get(key)) for key in ("school", "organization", "degree", "major")]
        parts = [part for part in parts if part]
        if not parts:
            return None
        joined = "、".join(parts)
        return _question(
            f"请介绍你在{joined}的学习经历，以及它如何支撑这个岗位。",
            [item.id],
            _star(situation=joined),
            True,
        ), f"教育背景「{joined}」缺少与岗位相关的实际案例，需要补充真实经历。"
    # basics/summary/other 不生成问题：姓名/自我评价无法作为面试证据。
    return None


def _requirement_question(requirement: JobRequirement) -> tuple[dict, str]:
    """岗位要求只用来提示准备方向；不写“我已满足”，因为模板无法证明匹配。"""
    text = _text(requirement.text)
    return _question(
        f"岗位要求「{text}」：请准备一个能证明你具备该能力的真实案例。",
        [requirement.id],
        _star(),
        True,
    ), f"岗位要求「{text}」缺少对应经历证据，需要补充真实案例。"


def _padding_questions(job_title: str, needed: int) -> list[dict]:
    """内容不足 5 个时用通用行为问题补齐；只提问，不预设任何经历。"""
    templates = [
        f"请用 STAR 介绍一段最能体现你胜任「{job_title}」的经历。",
        "请说明一次你在团队中推动问题解决的经历。",
        "请说明一次你学习新技能并应用到工作中的经历。",
        "请说明一次你在时间压力下完成任务的经历。",
        "请说明一次你与他人意见不一致、最终达成一致的经历。",
    ]
    return [_question(text, [], _star(), True) for text in templates[:needed]]


def _dedupe(items: list[str]) -> list[str]:
    """缺口按出现顺序去重，避免同一问题重复刷屏。"""
    seen, result = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _deterministic_questions(visible: list[ResumeItem], job_version, job_title: str) -> tuple[list[dict], list[str]]:
    """现有模板生成：从 confirmed 条目/要求出题，作为 Dify 不可用时的兜底。"""
    questions: list[dict] = []
    gaps: list[str] = []
    for item in visible:
        if len(questions) >= MAX_ITEM_QUESTIONS:
            break
        built = _item_question(item)
        if built is None:
            continue
        question, gap = built
        questions.append(question)
        if gap:
            gaps.append(gap)

    requirements = sorted(
        (row for row in job_version.requirements if _text(row.text)),
        key=lambda row: (0 if row.required else 1, -row.weight, row.position),
    )
    for requirement in requirements[:MAX_REQUIREMENT_QUESTIONS]:
        question, gap = _requirement_question(requirement)
        questions.append(question)
        gaps.append(gap)

    if len(questions) < MIN_QUESTIONS:
        padding = _padding_questions(job_title, MIN_QUESTIONS - len(questions))
        questions.extend(padding)
        gaps.append("部分问题缺少简历事实支撑，需要补充真实经历细节。")
    questions = questions[:MAX_QUESTIONS]
    # 只保留事实缺口，最多 6 条；不写“面试可能失败”等预测。
    return questions, _dedupe(gaps)[:6]


def _dify_inputs(resume_version, job_version, visible: list[ResumeItem], job_title: str) -> dict:
    """构造 A9 Start 输入：resume/job 为对象，发送前去掉联系方式字段。"""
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
        "instruction": "只根据 resume 与 job 中已有事实提问；STAR 缺什么就留空，不得编造经历或结果；所有 evidence ID 必须来自输入。",
    }


def _dify_questions(resume_version, job_version, visible: list[ResumeItem], job_title: str, client) -> tuple[list[dict], list[str]]:
    """调用 interview_v1 并校验严格 Schema 与证据 ID；越界抛错交给上层 fallback。"""
    result = client.run(INTERVIEW_WORKFLOW, _dify_inputs(resume_version, job_version, visible, job_title))
    output = InterviewAIOut.model_validate(result)
    # 只允许引用本次实际发送的可见条目与岗位要求；隐藏条目不应出现在 AI 输出里。
    allowed = {item.id for item in visible} | {
        requirement.id for requirement in job_version.requirements
    }
    questions = []
    for question in output.questions:
        if any(evidence_id not in allowed for evidence_id in question.evidence_ids):
            raise ValueError("invalid_evidence")
        questions.append(_question(question.question, question.evidence_ids, question.star.model_dump(), question.need_fact))
    return questions, output.weaknesses


def serialize_interview_prep(row: InterviewPrep) -> dict:
    """API 输出：问题/缺口 + 绑定版本，不返回 owner 等内部字段。

    warnings 只在本次生成时存在（未持久化）：模板 fallback 标 ai_fallback。
    """
    return {
        "id": row.id,
        "application_id": row.application_id,
        "job_version_id": row.job_version_id,
        "resume_version_id": row.resume_version_id,
        "status": row.status,
        "questions": row.questions or [],
        "weaknesses": row.weaknesses or [],
        "warnings": getattr(row, "ai_warnings", None) or [],
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def generate_interview_prep(db: Session, owner: str, application_id: str, client=None) -> InterviewPrep:
    """按投递固定引用的版本生成 draft 面试准备。

    校验顺序：投递归属 → 两个版本归属/父对象未删除 → 简历 confirmed → 岗位 confirmed。
    任何一步失败都不落库；通过后每次调用新增一条历史，允许用户保留多版问题。

    interview workflow 四要素齐全时优先调 Dify（client 仅供测试注入）；未配置、
    超时、Schema 失败或证据 ID 越界都回退模板，并在 warnings 标 ai_fallback。
    """
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    # active_* 同时校验父对象未进回收站；这里收敛成本模块的固定错误码。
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
    questions = None
    weaknesses: list[str] = []
    if workflow_configured(INTERVIEW_WORKFLOW):
        try:
            questions, weaknesses = _dify_questions(resume_version, job_version, visible, job_title, client or configured_client())
            audit_status, audit_messages = audit_content(
                "interview_prep",
                questions,
                {
                    "item_ids": [item.id for item in visible],
                    "requirement_ids": [requirement.id for requirement in job_version.requirements],
                },
                client=client,
            )
            if audit_status == "blocked":
                questions = None
                weaknesses = []
                warnings.extend(audit_messages)
            elif audit_status == "warning":
                warnings.extend(audit_messages)
        except Exception:
            # 任何 Dify 调用/校验失败都不能阻断生成：回退模板保证用户仍有练习材料。
            questions = None
    if questions is None:
        questions, weaknesses = _deterministic_questions(visible, job_version, job_title)
        warnings.append(AI_FALLBACK)

    row = InterviewPrep(
        owner_id=owner,
        application_id=application.id,
        job_version_id=application.job_version_id,
        resume_version_id=application.resume_version_id,
        status="draft",
        questions=questions,
        weaknesses=weaknesses,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    # 非列属性只用于本次响应提示，不落库。
    row.ai_warnings = warnings
    return row


def list_interview_preps(db: Session, owner: str, application_id: str) -> list[InterviewPrep]:
    """某条投递的面试准备历史，最新在前；投递不存在/越权统一 application_not_found。"""
    application = db.query(Application).filter_by(id=application_id, owner_id=owner).first()
    if application is None:
        raise ValueError("application_not_found")
    return (
        db.query(InterviewPrep)
        .filter_by(owner_id=owner, application_id=application_id)
        .order_by(InterviewPrep.created_at.desc(), InterviewPrep.id.desc())
        .all()
    )


def get_interview_prep(db: Session, owner: str, prep_id: str) -> InterviewPrep | None:
    """按 owner 读取；不存在与越权都返回 None，由路由统一 404。"""
    return db.query(InterviewPrep).filter_by(id=prep_id, owner_id=owner).first()


def _validate_evidence(db: Session, owner: str, row: InterviewPrep, questions: list[dict]) -> None:
    """证据 ID 必须来自该投递固定引用的简历条目/岗位要求，防止跨投递伪造引用。

    为什么重新读 application 而不是信任 interview_preps 上的冗余版本 ID：
    投递是版本归属的权威来源，按它校验才能保证“证据属于这条投递”。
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
    allowed = item_ids | requirement_ids
    for question in questions:
        for evidence_id in question.get("evidence_ids", []):
            if evidence_id not in allowed:
                raise ValueError("invalid_evidence")


def update_interview_prep(
    db: Session,
    owner: str,
    prep_id: str,
    questions: list[dict] | None = None,
    weaknesses: list[str] | None = None,
) -> InterviewPrep:
    """编辑 draft 的问题/缺口；非 draft 一律拒绝，证据 ID 必须属于该投递版本。"""
    row = get_interview_prep(db, owner, prep_id)
    if row is None:
        raise ValueError("interview_prep_not_found")
    if row.status != "draft":
        raise ValueError("interview_prep_not_draft")
    if questions is not None:
        _validate_evidence(db, owner, row, questions)
        row.questions = questions
    if weaknesses is not None:
        row.weaknesses = weaknesses
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return row
