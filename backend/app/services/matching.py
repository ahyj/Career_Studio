import re
from app.models import Job, JobRequirement, JobVersion, Match, MatchItem, Resume, ResumeVersion

RULE_VERSION = "match_v1"
ALIASES = {"js": "javascript", "ts": "typescript", "py": "python", "postgres": "postgresql"}

def list_jobs(db, owner):
    """按当前所有者列出岗位版本和结构化要求。"""
    return db.query(Job).filter_by(owner_id=owner).order_by(Job.created_at.desc()).all()

def list_resumes(db, owner):
    """按当前所有者列出简历及版本，供岗位匹配选择。"""
    return db.query(Resume).filter_by(owner_id=owner).order_by(Resume.created_at.desc()).all()

def update_job_version(db, owner, version_id, title, jd_text):
    """只允许修改草稿 JD，已确认版本必须保持不可变。"""
    version = db.query(JobVersion).filter_by(id=version_id, owner_id=owner).first()
    if not version:
        raise ValueError("job_version_not_found")
    if version.status != "draft":
        raise ValueError("confirmed_job_immutable")
    version.title = title
    version.jd_text = jd_text
    version.job.title = title
    db.commit()
    db.refresh(version)
    return version

def _tokens(text: str) -> set[str]:
    """归一化岗位要求与简历文本，保证别名比较结果稳定。"""
    return {ALIASES.get(x, x) for x in re.findall(r"[a-zA-Z][a-zA-Z0-9+#.-]*", text.lower())}

def _evaluate(req, items):
    """返回稳定的状态、分数、原因，以及可追溯到简历条目的证据。"""
    wanted = _tokens(req.text); evidence = []
    for item in items:
        if not item.visible: continue
        hay = str(item.data)
        if wanted and wanted <= _tokens(hay): evidence.append({"item_id": item.id, "field": item.item_type, "snippet": hay[:240], "strength": "direct"})
    if evidence: return "matched", 1.0, "简历条目包含要求关键词。", evidence
    all_text = " ".join(str(i.data) for i in items if i.visible).lower()
    if any(t in all_text for t in wanted): return "partial", 0.5, "简历仅提供部分相关信息。", []
    if req.category in {"education", "experience"} and not any(t in all_text for t in wanted): return "unknown", None, "简历未提供足够信息。", []
    return "missing_evidence", 0.0, "未找到可引用证据。", []

def create_match(db, owner, resume_version_id, job_version_id):
    """基于已确认版本保存不可变报告；unknown 的分数保持为 null。"""
    rv = db.query(ResumeVersion).filter_by(id=resume_version_id, owner_id=owner, status="confirmed").first()
    jv = db.query(JobVersion).filter_by(id=job_version_id, owner_id=owner, status="confirmed").first()
    if not rv or not jv: raise ValueError("confirmed_versions_required")
    reqs = list(jv.requirements)
    if not reqs: raise ValueError("job_has_no_requirements")
    results = [_evaluate(r, rv.items) for r in reqs]
    # unknown 要求不进入分数分母，但仍计入覆盖率统计。
    total = sum(r.weight for r in reqs); evaluated = [(r, x) for r, x in zip(reqs, results) if x[1] is not None]
    eval_weight = sum(r.weight for r, _ in evaluated); score = sum(r.weight*x[1] for r, x in evaluated) / eval_weight if eval_weight else None
    evidence_weight = sum(r.weight for r, x in zip(reqs, results) if x[3]); required = [x for x in zip(reqs, results) if x[0].required]
    matched_required = sum(r.weight for r, x in required if x[0] == "matched"); req_weight = sum(r.weight for r, _ in required)
    hard = "failed" if any(x[0] == "missing_evidence" for _, x in required) else ("unknown" if any(x[0] == "unknown" for _, x in required) else "passed")
    m = Match(owner_id=owner, resume_version_id=rv.id, job_version_id=jv.id, rule_version=RULE_VERSION, overall_score=score, weighted_coverage=eval_weight/total, evidence_coverage=evidence_weight/total, required_coverage=matched_required/req_weight if req_weight else 0, hard_status=hard, confidence=eval_weight/total, summary={"unknown_count": sum(x[0] == "unknown" for x in results), "requirement_count": len(reqs)})
    m.items = [MatchItem(requirement_id=r.id, status=x[0], score=x[1], reason=x[2], evidence=x[3]) for r, x in zip(reqs, results)]
    db.add(m); db.commit(); db.refresh(m); return m

def serialize_match(db, match):
    """返回报告摘要和逐条证据，供界面定位到简历条目。"""
    requirements = {
        requirement.id: requirement
        for requirement in db.query(JobRequirement).join(JobVersion).filter(
            JobVersion.owner_id == match.owner_id,
            JobVersion.id == match.job_version_id,
        ).all()
    }
    items = []
    for item in match.items:
        requirement = requirements.get(item.requirement_id)
        if requirement is None:
            continue
        items.append({
            "requirement_id": requirement.id,
            "requirement_text": requirement.text,
            "category": requirement.category,
            "required": requirement.required,
            "status": item.status,
            "score": item.score,
            "reason": item.reason,
            "evidence": item.evidence,
        })
    return {
        "id": match.id,
        "created_at": match.created_at.isoformat() if match.created_at else None,
        "resume_version_id": match.resume_version_id,
        "job_version_id": match.job_version_id,
        "rule_version": match.rule_version,
        "overall_score": match.overall_score,
        "weighted_coverage": match.weighted_coverage,
        "evidence_coverage": match.evidence_coverage,
        "required_coverage": match.required_coverage,
        "hard_status": match.hard_status,
        "confidence": match.confidence,
        "summary": match.summary,
        "items": items,
    }

def list_matches(db, owner, job_version_id=None, resume_version_id=None):
    """按当前所有者列出不可变历史报告，可按输入版本筛选。"""
    query = db.query(Match).filter_by(owner_id=owner)
    if job_version_id:
        query = query.filter_by(job_version_id=job_version_id)
    if resume_version_id:
        query = query.filter_by(resume_version_id=resume_version_id)
    return [serialize_match(db, row) for row in query.order_by(Match.created_at.desc()).all()]

def get_match(db, owner, match_id):
    """读取当前所有者的匹配报告及其证据。"""
    match = db.query(Match).filter_by(id=match_id, owner_id=owner).first()
    return serialize_match(db, match) if match else None
