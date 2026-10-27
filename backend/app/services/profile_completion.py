"""资料补全服务（V1.5 FUT-13）：把匹配缺口转成问题，并把用户回答落成新草稿。

边界：
- 只读匹配报告与 confirmed 简历版本，不调用 Dify、不做语义推断，也不替用户补写经历；
- 问题只复述岗位要求原文，不暗示答案、不预设用户已经具备该经历；
- 回答只作为 summary 条目写入新建 draft，原 confirmed 版本保持不变，也不自动确认。

数据复用：不新增表，问题按请求实时生成；回答写入 resume_versions/resume_items。
"""
from sqlalchemy.orm import Session

from app.models import Match, ResumeItem, ResumeVersion
from app.services.matching import serialize_match
from app.services.resumes import active_resume_version

# 只有“证据缺失/无法判断”才是资料补全的输入；matched/partial 不缺证据，不提问。
GAP_STATUSES = {"missing_evidence", "unknown"}
# 最多 8 个问题：与一屏可处理的数量对齐，缺口过多时按报告顺序截断。
MAX_QUESTIONS = 8


def generate_profile_questions(db: Session, owner: str, match_id: str) -> dict:
    """把匹配报告里的缺口逐条转成中立问题；只读，不写任何数据。

    为什么一条缺口对应一个问题：用户回答后要能按 requirement 逐条回填；
    合并多个要求会让回答无法对应到具体证据。status 原样返回匹配条目的状态，
    前端据此区分“证据缺失”和“无法判断”。
    """
    match = db.query(Match).filter_by(id=match_id, owner_id=owner).first()
    if match is None:
        raise ValueError("match_not_found")
    report = serialize_match(db, match)
    questions = [
        {
            "requirement_id": item["requirement_id"],
            "requirement_text": item["requirement_text"],
            # 中立问法：只要求用户补充真实经历/证据，不提示答案内容，也不假设用户具备。
            "question": f"请补充你在「{item['requirement_text']}」方面的真实经历或证据。",
            "status": item["status"],
        }
        for item in report["items"]
        if item["status"] in GAP_STATUSES
    ][:MAX_QUESTIONS]
    return {"match_id": match.id, "questions": questions}


def create_profile_draft(db: Session, owner: str, match_id: str, answers: list[dict]) -> dict:
    """把用户回答追加到由 confirmed 版本复制出的新 draft；原版本不动、不自动确认。

    校验顺序：匹配归属（404）→ 答案非空（400）→ 源版本归属/父简历未删除。
    为什么复制可见条目而不是改原版本：confirmed 不可变是数据规则；用户还要在
    编辑器里确认，不可见条目是用户主动隐藏的内容，不复制到新草稿。
    为什么用最大 position+1 作为回答起点：条目 position 可能稀疏（删除过条目），
    按条目数递增会与已有 position 撞号，排序结果不确定。
    """
    match = db.query(Match).filter_by(id=match_id, owner_id=owner).first()
    if match is None:
        raise ValueError("match_not_found")
    texts = [str(answer.get("text", "")).strip() for answer in answers]
    if not texts or any(not text for text in texts):
        raise ValueError("profile_answers_empty")
    try:
        source = active_resume_version(db, owner, match.resume_version_id)
    except ValueError:
        raise ValueError("version_not_found")

    # shortcut: 并发创建可能撞 (resume_id, number) 唯一键；本地单用户可接受，多用户前需加重试或锁。
    latest = max((version.number for version in source.resume.versions), default=0)
    draft = ResumeVersion(
        resume_id=source.resume_id,
        owner_id=owner,
        number=latest + 1,
        title=source.title,
        restored_from_id=source.id,
    )
    visible = [item for item in source.items if item.visible]
    draft.items = [
        ResumeItem(
            owner_id=owner,
            item_type=item.item_type,
            data=item.data.copy(),
            position=item.position,
            visible=item.visible,
        )
        for item in visible
    ]
    next_position = max((item.position for item in visible), default=-1) + 1
    for offset, text in enumerate(texts):
        draft.items.append(
            ResumeItem(
                owner_id=owner,
                item_type="summary",
                data={"text": text},
                position=next_position + offset,
            )
        )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return {"resume_id": source.resume_id, "version_id": draft.id, "item_count": len(draft.items)}
