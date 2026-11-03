"""确定性匹配引擎：把已确认的岗位要求逐条对照已确认的简历条目，输出可复现报告。

边界：只做规则匹配与打分，不调用 AI，也不改写简历/岗位；输入必须是 confirmed 版本。
依赖：SQLAlchemy 模型层；由 app.api.routes 的 /api/matches 端点调用。
规则与状态语义见 docs/02 §7；任何改变匹配行为的修改都必须升级 RULE_VERSION，旧报告不重算。

已知限制（本轮明确保留，改进前不得宣称“完全理解中文”）：
1. 否定判定取概念前 4 个、后 3 个“非空白”字符组成窗口：空格不再截断否定词，
   “不熟悉 Python”“未使用 Python”“不 熟悉 Python”均已覆盖；窗口刻意取小，
   是为了不把“具备良好的沟通能力”误判成否定。跨分句否定（“不熟悉……，但了解 Python”）
   仍可能漏判：窗口只做局部字符判定，不跨分句理解语义。窗口内的正向词
   （非常/无比/未来/不同/不断/不仅/无论/无数/不久/不了）已排除，不再误伤正向表述。
2. 年限、学历层级、语言等级尚未结构化，仍按文本概念比较；§7.2 的归一化只做了别名与限定词。
3. 2 字概念嵌在更长词里判 missing（“数据”不命中“数据库”），用漏判换掉假命中。
4. 只覆盖基本区 CJK（U+4E00–U+9FFF），繁体字与扩展区汉字未纳入。
5. ALIASES/QUALIFIERS 仍硬编码在本文件，尚未抽成版本化配置（对应 P04）。
"""
import re
import unicodedata

from app.models import Job, JobRequirement, JobVersion, Match, MatchItem, Resume, ResumeVersion
from app.services.job_versions import active_job_version
from app.services.resumes import active_resume_version

# match_v1 → match_v2 的行为差异（v2 为当前最终行为）：
# 1. 中文从“只比 ASCII 词元、整段子串兜底”改为“概念级匹配”：CJK 连续片段按连词切分后逐概念比较。
# 2. 增加 NFKC 归一化：全角“Ｐｙｔｈｏｎ”与半角“Python”得到同一结果。
# 3. 增加最小否定判定：概念前 4 个/后 3 个非空白字符窗口出现否定词时视为未命中
#    （窗口跳过空白，避免“不熟悉 Python”里的空格把“不”挤出判定范围）。
# 4. 限定词只在前缀/尾缀边界剥离，不再全局 replace；partial 只按概念级共享判断。
# 旧报告保留 match_v1 不重算，新报告写 match_v2，便于解释分数差异并复现同一输入的结果。
RULE_VERSION = "match_v2"
ALIASES = {"js": "javascript", "ts": "typescript", "py": "python", "postgres": "postgresql"}
# ASCII 词元：允许词内 . + # -（node.js / c++ / c# / full-stack）；
# 词尾的 . 与 - 由 _ascii_token 去掉，避免“Python.”与“Python”不相等。
ASCII_TOKEN = re.compile(r"[a-zA-Z][a-zA-Z0-9+#.-]*")
CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
# CJK 连词：两侧各至少 2 个汉字才切分，避免把“参与/及时/和谐”拆坏；“以及”优先整体消费。
CJK_CONJUNCTION = re.compile(r"(?<=[\u4e00-\u9fff]{2})(?:以及|[和与及或])(?=[\u4e00-\u9fff]{2})")
# 前缀限定词：只在概念开头剥离，且不留下单个汉字（否则“熟练度”会被削成“度”）。
# 不做全局 replace，避免“优先级”里的“优先”被误删成“级”。
PREFIX_QUALIFIERS = (
    "熟练掌握", "良好的", "优秀的", "较强的", "熟练", "具有", "会用",
    "良好", "熟悉", "掌握", "了解", "具备", "精通",
)
# 尾缀限定词：只在概念结尾剥离。
SUFFIX_QUALIFIERS = ("及以上", "以上", "以下", "优先")
# “学历”是教育要求专属尾缀；其他类别出现“学历”按原文保留，避免削掉有效名词。
EDUCATION_SUFFIX = ("学历",)
# 否定标记与短语：概念前/后非空白窗口命中即视为未命中（最小否定判定，见模块头限制 1）。
NEGATION_CHARS = "不无非未没"
# 短语否定：缺乏/欠缺/不善于 通常出现在概念前，较差/不足/欠佳/较弱 通常出现在概念后；
# 窗口同时包含概念两侧，因此不区分前后缀，统一按短语包含判定。
NEGATION_PHRASES = ("缺乏", "欠缺", "不善于", "较差", "不足", "欠佳", "较弱")
# 正向词白名单：这些多字词里的“不/无/非/未/没”不表达否定。
# 为什么需要：否定判定只按单字扫描时，“非常熟悉Python”“未来Python”会把正向证据
# 误判成否定；这里只在既有窗口内剔除这些词，不放大窗口，也不影响跨分句漏判的取舍。
NEGATION_FALSE_POSITIVES = (
    "非常", "无比", "未来", "不同", "不断", "不仅", "无论", "无数", "不久", "不了",
)
# 泛化词：2 字共享只是这类词时不算 partial，避免“沟通能力”被“能力”判成部分命中。
GENERIC_SHARED = {"能力", "经验", "系统", "管理", "技术", "工作", "相关"}

# JD 图片只认这几种 data URL 前缀。为什么不收 http URL/SVG：岗位数据来自用户粘贴，
# 存任意来源会让前端 img 去加载外部内容；SVG 还可能带脚本。长度上限由 Schema 卡（超长 422）。
JD_IMAGE_PREFIXES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")


def clean_company(value: str | None) -> str | None:
    """公司名去首尾空白；空串/纯空白返回 None，与旧数据的“未填写”保持同一表示。"""
    return (value or "").strip() or None


def clean_jd_image(value: str | None) -> str | None:
    """只保留合法 data URL；空串或前缀非法返回 None，由调用方落 NULL。

    为什么非法前缀不报 422：契约要求服务端静默丢弃，旧调用方带普通 URL 时岗位仍可创建；
    超长仍由 Pydantic 返回 422，避免把超大图片写进库。
    """
    return value if value and value.startswith(JD_IMAGE_PREFIXES) else None


def list_jobs(db, owner):
    """按当前所有者列出岗位版本和结构化要求；回收站里的岗位不再参与匹配选择。"""
    return db.query(Job).filter(Job.owner_id == owner, Job.deleted_at.is_(None)).order_by(Job.created_at.desc()).all()

def list_resumes(db, owner):
    """按当前所有者列出简历及版本，供岗位匹配选择；回收站里的简历不出现。"""
    return db.query(Resume).filter(Resume.owner_id == owner, Resume.deleted_at.is_(None)).order_by(Resume.created_at.desc()).all()

def update_job_version(db, owner, version_id, title, jd_text, company=None, jd_image=None):
    """只允许修改草稿 JD，已确认版本必须保持不可变。

    company/jd_image 传 None 表示本次不修改（兼容旧调用方），空串表示显式清空：
    company 落在 Job 级（同一岗位各版本共用），jd_image 落在当前版本级（旧版本保留旧图）。
    """
    version = active_job_version(db, owner, version_id)
    if version.status != "draft":
        raise ValueError("confirmed_job_immutable")
    version.title = title
    version.jd_text = jd_text
    version.job.title = title
    if company is not None:
        version.job.company = clean_company(company)
    if jd_image is not None:
        version.jd_image = clean_jd_image(jd_image)
    db.commit()
    db.refresh(version)
    return version

def _normalize(text: str) -> str:
    """NFKC + 小写 + 折叠空白：全角“Ｐｙｔｈｏｎ”与半角“Python”必须得到同一结果。"""
    normalized = unicodedata.normalize("NFKC", str(text)).lower()
    return re.sub(r"\s+", " ", normalized).strip()


def _ascii_token(match: re.Match) -> str:
    """返回去掉尾部标点的 ASCII 词元，保留词内 . + # -。

    为什么：ASCII_TOKEN 允许 . 和 - 出现在词内，也会把句末句点吞进词尾
    （“Python.” 得到 “python.”）；只 rstrip 尾部的 . 和 -，因此
    node.js / c++ / c# / full-stack 不受影响，Python. / SQL, / JS) 与裸词等价。
    逗号、分号、冒号、括号本就不在词元字符集内，无需额外处理。
    """
    return match.group().rstrip(".-")


def _strip_qualifiers(text: str, category: str | None = None) -> str:
    """剥离概念首/尾的限定词，只做前缀/尾缀匹配，不做全局 replace。

    为什么：要求常写成“熟练掌握Python”“本科及以上学历”，简历写“Python”“本科”；
    不剥离会把表述差异当成能力差异。限定词只在概念边界出现才剥离，
    否则“优先级”里的“优先”会被误删成单字“级”，“相关经验”也会被误删。
    “学历”只在 education 类别作为尾缀剥离。
    """
    suffixes = SUFFIX_QUALIFIERS + (EDUCATION_SUFFIX if category == "education" else ())
    changed = True
    while changed:
        changed = False
        for word in PREFIX_QUALIFIERS:
            # 剩余 1 字时不剥：避免把“熟练度”削成无意义的单字。
            if text.startswith(word) and len(text) - len(word) != 1:
                text = text[len(word):].strip()
                changed = True
                break
        if changed:
            continue
        for word in suffixes:
            if text.endswith(word) and len(text) - len(word) != 1:
                text = text[:-len(word)].strip()
                changed = True
                break
    return text


def _concepts(text: str, category: str | None = None) -> list[str]:
    """提取可比对概念：ASCII 词元（含别名）+ 按连词切分后的 CJK 片段。

    单字 CJK 直接丢弃：单字在任意词语里都会出现，既不能当命中，也不该让要求变成 0 分；
    没有概念时由 _evaluate 判 unknown。
    """
    cleaned = _normalize(text)
    concepts: list[str] = []
    for match in ASCII_TOKEN.finditer(cleaned):
        token = _ascii_token(match)
        concept = ALIASES.get(token, token)
        if concept not in concepts:
            concepts.append(concept)
    for run in CJK_RUN.findall(cleaned):
        # 先按连词切分，再逐段剥离前缀：这样“沟通能力和熟练掌握Python”两段都干净。
        for part in CJK_CONJUNCTION.split(run):
            part = _strip_qualifiers(part, category)
            if len(part) >= 2 and part not in concepts:
                concepts.append(part)
    return concepts


def _occurrences(concept: str, text: str) -> list[tuple[int, int]]:
    """返回概念在文本中的出现区间，供否定判定定位。

    - ASCII 概念按词元边界比较，避免“py”命中“python”内部。
    - CJK 长度≥3 用子串：简历长句包含该概念即算出现。
    - CJK 长度==2 只匹配独立片段，不做子串：“数据”不能命中“数据库”，
      否则 2 字要求会把无关词判成 matched，硬性要求还会从 failed 翻成 passed。
    """
    if CJK_RUN.search(concept):
        if len(concept) >= 3:
            return [match.span() for match in re.finditer(re.escape(concept), text)]
        standalone = re.compile(rf"(?<![\u4e00-\u9fff]){re.escape(concept)}(?![\u4e00-\u9fff])")
        return [match.span() for match in standalone.finditer(text)]
    spans = []
    for match in ASCII_TOKEN.finditer(text):
        token = _ascii_token(match)
        if ALIASES.get(token, token) == concept:
            spans.append(match.span())
    return spans


def _window_has_negation(window: str) -> bool:
    """判断窗口内是否有真正的否定：先屏蔽正向词里的否定字，再按单字/短语判定。

    为什么不能只看单字：非常、无比、未来、不同等正向词本身含“非/无/未/不”，
    直接扫描会把“非常熟悉Python”误判成否定。屏蔽只在窗口内进行，不扩大窗口，
    因此不会把“不熟悉Python”里的“不”一起吞掉。
    """
    masked = window
    for word in NEGATION_FALSE_POSITIVES:
        masked = masked.replace(word, "□" * len(word))
    if any(char in NEGATION_CHARS for char in masked):
        return True
    return any(phrase in window for phrase in NEGATION_PHRASES)


def _nonspace_window(text: str, start: int, end: int, before: int = 4, after: int = 3) -> str:
    """取概念前 before 个、后 after 个非空白字符，拼成否定判定窗口。

    为什么不用固定位置切片：概念与否定词之间常有空格（“不熟悉 Python”“不 熟悉 Python”），
    按字符位置硬切会把“不/未”挤出窗口，只剩“悉/用”，导致否定被误判成命中。
    这里跳过空白计数，让否定词无论是否紧贴概念都留在窗口内；窗口长度仍刻意取小，
    避免把跨分句或正向语境误判成否定。换行是 resume_norm 的条目分隔符
    （_normalize 已把条目内换行折成空格），遇到即截断，避免把上一条的否定词带到下一条。
    """
    prefix = ""
    index = start - 1
    while index >= 0 and len(prefix) < before:
        if text[index] == "\n":
            break
        if not text[index].isspace():
            prefix = text[index] + prefix
        index -= 1
    suffix = ""
    index = end
    while index < len(text) and len(suffix) < after:
        if text[index] == "\n":
            break
        if not text[index].isspace():
            suffix += text[index]
        index += 1
    return prefix + suffix


def _negated(text: str, start: int, end: int) -> bool:
    """判断一次出现是否处于否定语境：前 4 个、后 3 个非空白字符窗口。

    窗口按“非空白字符”而不是固定字符位置取，是因为中文里否定词与概念之间
    常插空格（“不熟悉 Python”“不 熟悉 Python”）；固定位置切片会漏掉“不/未”，
    把明确否定误判成命中。窗口仍取小，宁可漏判跨分句否定，
    也不把“具备良好的沟通能力”误判成否定（见模块头限制 1）。
    """
    return _window_has_negation(_nonspace_window(text, start, end))


def _concept_present(concept: str, text: str) -> bool:
    """概念是否在文本中至少有一次非否定出现。"""
    return any(not _negated(text, start, end) for start, end in _occurrences(concept, text))


def _concept_negated(concept: str, text: str) -> bool:
    """概念是否出现过但全部处于否定语境（“无沟通能力”“沟通能力较差”）。"""
    occurrences = _occurrences(concept, text)
    return bool(occurrences) and all(_negated(text, start, end) for start, end in occurrences)


def _concept_partially_present(concept: str, resume_fragments: set[str]) -> bool:
    """判断 CJK 概念是否只是部分命中（与简历片段共享前缀或后缀）。

    共享 2 字且属于泛化词（能力/经验/系统/管理/技术/工作/相关）不算 partial：
    否则“沟通能力”对“能力”会被判成部分命中，硬性要求还会从 failed 翻成 passed。
    共享 ≥3 字或非泛化 2 字才算 partial。2 字概念不参与部分命中，避免退回子串匹配。
    """
    if not CJK_RUN.search(concept) or len(concept) < 3:
        return False
    for fragment in resume_fragments:
        limit = min(len(concept), len(fragment))
        for size in range(2, limit + 1):
            if concept[:size] == fragment[:size] or concept[-size:] == fragment[-size:]:
                shared = concept[:size] if concept[:size] == fragment[:size] else concept[-size:]
                if size >= 3 or shared not in GENERIC_SHARED:
                    return True
    return False


def _evaluate(req, items):
    """返回稳定的状态、分数、原因，以及可追溯到简历条目的证据。

    判定顺序（对应 docs/02 §7.4/§7.6/§7.7）：
    1. 要求没有可比对概念（纯标点/纯单字）→ unknown：解析不到不等于“简历明确没有”，
       不能记 0 分，否则会把“不知道”伪装成“已确认缺失”。
    2. 所有概念都在简历中完整命中（且非否定）→ matched 1.0，并附 item_id/snippet 证据。
    3. 只有部分概念命中，或某个概念只部分命中 → partial 0.5。
    4. 零命中：教育/经历类 → unknown（简历未提供足够信息）。
    5. 其他类别零命中 → missing_evidence 0（证据缺失，不是 unknown）。
    """
    concepts = _concepts(req.text, req.category)
    if not concepts:
        return "unknown", None, "要求文本没有可比对概念，无法判断。", []
    visible = [item for item in items if item.visible]
    resume_norm = "\n".join(_normalize(str(item.data)) for item in visible)
    resume_fragments = set(CJK_RUN.findall(resume_norm))
    full_hits = [c for c in concepts if _concept_present(c, resume_norm)]
    if len(full_hits) == len(concepts):
        evidence = []
        for item in visible:
            item_norm = _normalize(str(item.data))
            if any(_concept_present(c, item_norm) for c in concepts):
                evidence.append({"item_id": item.id, "field": item.item_type, "snippet": str(item.data)[:240], "strength": "direct"})
        return "matched", 1.0, "简历条目包含要求概念。", evidence
    # 被否定的概念不参与 partial：否则“沟通能力较差”会因共享前缀“沟通”被判 partial，
    # 否定判定形同虚设；否定是明确的“未命中”，不是“部分命中”。
    partial = any(
        _concept_partially_present(c, resume_fragments)
        for c in concepts
        if c not in full_hits and not _concept_negated(c, resume_norm)
    )
    if full_hits or partial:
        return "partial", 0.5, "简历仅提供部分相关概念。", []
    if req.category in {"education", "experience"}:
        return "unknown", None, "简历未提供足够信息。", []
    return "missing_evidence", 0.0, "未找到可引用证据。", []

def create_match(db, owner, resume_version_id, job_version_id):
    """基于已确认版本保存不可变报告；unknown 的分数保持为 null。"""
    rv = active_resume_version(db, owner, resume_version_id)
    jv = active_job_version(db, owner, job_version_id)
    if rv.status != "confirmed" or jv.status != "confirmed": raise ValueError("confirmed_versions_required")
    reqs = list(jv.requirements)
    if not reqs: raise ValueError("job_has_no_requirements")
    results = [_evaluate(r, rv.items) for r in reqs]
    # unknown 要求不进入分数分母，但仍计入覆盖率统计。
    total = sum(r.weight for r in reqs); evaluated = [(r, x) for r, x in zip(reqs, results) if x[1] is not None]
    eval_weight = sum(r.weight for r, _ in evaluated); score = sum(r.weight*x[1] for r, x in evaluated) / eval_weight if eval_weight else None
    evidence_weight = sum(r.weight for r, x in zip(reqs, results) if x[3]); required = [x for x in zip(reqs, results) if x[0].required]
    matched_required = sum(r.weight for r, x in required if x[0] == "matched"); req_weight = sum(r.weight for r, _ in required)
    # 严格按 docs/02 §7.5：任一硬性 missing_evidence → failed；否则任一硬性 unknown → unknown；
    # 否则 passed。partial 表示只命中部分概念，不改 hard_status（§7.5 未把它列为失败条件）。
    required_statuses = [x[0] for _, x in required]
    if any(status == "missing_evidence" for status in required_statuses):
        hard = "failed"
    elif any(status == "unknown" for status in required_statuses):
        hard = "unknown"
    else:
        hard = "passed"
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
