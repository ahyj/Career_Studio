"""FUT-04：多岗位匹配对比、简历版本 diff、匹配报告 Markdown 导出。

全部只读：不修改 Match/MatchItem，也不重新打分；对比只把现有报告放在一起。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import JobVersion, Match, ResumeItem, ResumeVersion
from app.services.matching import serialize_match

COMPARE_NOTE = "只读对比，不改变原匹配结果"


def compare_matches(db: Session, owner: str, ids: list[str]) -> dict:
    """对比 2–3 个匹配报告，返回原报告与统一口径的指标。

    为什么拒绝重复：重复选择会让同一报告占两个位置，掩盖真实差异。
    为什么先校验数量：超过 3 个不再查库，避免用超量 id 探测他人数据。
    不存在的 id 与越权 id 统一抛 match_not_found，不区分“不存在”和“不是你的”。
    """
    clean = [item.strip() for item in ids if item.strip()]
    if not 2 <= len(clean) <= 3 or len(set(clean)) != len(clean):
        raise ValueError("compare_invalid_selection")
    rows = {row.id: row for row in db.query(Match).filter(Match.id.in_(clean), Match.owner_id == owner).all()}
    if len(rows) != len(clean):
        raise ValueError("match_not_found")
    matches = [serialize_match(db, rows[match_id]) for match_id in clean]
    metrics = [
        {
            "match_id": item["id"],
            "overall_score": item["overall_score"],
            "weighted_coverage": item["weighted_coverage"],
            "evidence_coverage": item["evidence_coverage"],
            "required_coverage": item["required_coverage"],
            "hard_status": item["hard_status"],
            "unknown_count": (item["summary"] or {}).get("unknown_count", 0),
        }
        for item in matches
    ]
    return {"matches": matches, "metrics": metrics, "note": COMPARE_NOTE}


def _item_payload(item: ResumeItem) -> dict:
    return {"id": item.id, "item_type": item.item_type, "data": item.data, "position": item.position, "visible": item.visible}


def diff_resume_versions(db: Session, owner: str, left_id: str, right_id: str) -> dict:
    """比较两个简历版本的条目差异，返回 added/removed/changed 并按 position 排序。

    为什么不能只按 id 比较：复制/恢复/AI 应用都会生成新的条目 id，纯 id diff 会把
    所有条目判成“全删全增”。所以先按 id 对齐，剩下未对齐的再按 (item_type, position)
    配对视为“修改”；仍配不上的才是新增/删除。changed 带 before/after 完整条目。
    """
    left = db.query(ResumeVersion).filter_by(id=left_id, owner_id=owner).first()
    right = db.query(ResumeVersion).filter_by(id=right_id, owner_id=owner).first()
    if left is None or right is None:
        raise ValueError("resume_version_not_found")
    left_map = {item.id: item for item in left.items}
    right_map = {item.id: item for item in right.items}
    added, removed, changed = [], [], []
    for item_id in list(left_map):
        if item_id in right_map:
            before, after = left_map.pop(item_id), right_map.pop(item_id)
            if (before.data, before.visible, before.item_type, before.position) != (after.data, after.visible, after.item_type, after.position):
                changed.append({"before": _item_payload(before), "after": _item_payload(after)})
    # 剩余条目按 (item_type, position) 配对：跨版本复制后 id 必变，这是唯一稳定的“同一条目”线索。
    remaining = {(item.item_type, item.position): item for item in right_map.values()}
    for item in list(left_map.values()):
        counterpart = remaining.pop((item.item_type, item.position), None)
        if counterpart is None:
            removed.append(_item_payload(item))
        else:
            right_map.pop(counterpart.id)
            changed.append({"before": _item_payload(item), "after": _item_payload(counterpart)})
    added.extend(_item_payload(item) for item in right_map.values())
    added.sort(key=lambda entry: entry["position"])
    removed.sort(key=lambda entry: entry["position"])
    changed.sort(key=lambda entry: entry["after"]["position"])
    return {"added": added, "removed": removed, "changed": changed}


def _percent(value: float | None) -> str:
    return "未评估" if value is None else f"{value * 100:.1f}%"


def render_match_markdown(db: Session, owner: str, match_id: str) -> str:
    """生成匹配报告 Markdown 文本；只读，不写文件、不调用 Dify。

    内容与 /matches/{id} 同源（serialize_match），保证界面与导出看到同一份结果；
    分数/覆盖率/硬性结论原样输出，只做百分比格式化。
    """
    match = db.query(Match).filter_by(id=match_id, owner_id=owner).first()
    if match is None:
        raise ValueError("match_not_found")
    report = serialize_match(db, match)
    job_version = db.query(JobVersion).filter_by(id=match.job_version_id, owner_id=owner).first()
    resume_version = db.query(ResumeVersion).filter_by(id=match.resume_version_id, owner_id=owner).first()
    job_title = job_version.job.title if job_version else "未知岗位"
    job_line = f"- 岗位版本：v{job_version.number}（{job_version.title}）" if job_version else f"- 岗位版本：{match.job_version_id}"
    resume_line = f"- 简历版本：v{resume_version.number}（{resume_version.title}）" if resume_version else f"- 简历版本：{match.resume_version_id}"
    lines = [
        f"# 匹配报告：{job_title}",
        "",
        job_line,
        resume_line,
        f"- 规则版本：{report['rule_version']}",
        f"- 总分：{_percent(report['overall_score'])}",
        f"- 加权覆盖率：{_percent(report['weighted_coverage'])}",
        f"- 证据覆盖率：{_percent(report['evidence_coverage'])}",
        f"- 硬性覆盖率：{_percent(report['required_coverage'])}",
        f"- 硬性结论：{report['hard_status']}",
        f"- unknown 数：{(report['summary'] or {}).get('unknown_count', 0)}",
        "",
        "## 逐条结果",
        "",
    ]
    for item in report["items"]:
        lines.append(f"### {item['requirement_text']}")
        lines.append("")
        lines.append(f"- 类别：{item['category']}")
        lines.append(f"- 硬性要求：{'是' if item['required'] else '否'}")
        lines.append(f"- 状态：{item['status']}")
        lines.append(f"- 得分：{_percent(item['score'])}")
        lines.append(f"- 原因：{item['reason']}")
        if item["evidence"]:
            lines.append("- 证据：")
            for evidence in item["evidence"]:
                lines.append(f"  - {evidence.get('field', '')}: {evidence.get('snippet', '')}")
        lines.append("")
    return "\n".join(lines)
