"""OCR 校正文本 → 结构化简历草稿（确定性规则解析）。

职责：把 file_texts 里的文本按常见中文简历版式切成 basics / summary /
experience / project / education / skills，并落成 Resume + draft
ResumeVersion + ResumeItem。

边界（docs/05 §3.1「校正后可结构化」）：
- 只做行/段落级启发式识别；识别不到就留空或跳过，绝不补造文本里没有的事实。
- 不调用 Dify/模型、不读原文件、不写 confirmed、不改已有简历。
- 输出永远是 draft，必须由用户逐条核对后自行确认。
- 同一份文本重复调用会各生成一份新草稿，是否复用由调用方决定。

已知限制：
1. 章节标题按常见中文别名识别，标题被 OCR 打错（如「工作经厉」）时该段会退化为
   正文/简介，不会猜成工作经历；宁缺勿造。
2. 工作/项目/教育条目按「日期区间、组织/职位关键词、空行、项目符号」拆段；没有
   任何分隔的连续长文本可能被并成一条，用户需自行拆开。
3. 姓名只认 2–4 个汉字或显式「姓名：」；英文名、复姓超 4 字等保持留空。
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.models import ResumeItem
from app.services.resumes import create_resume

# 章节标题别名；匹配时按别名长度从长到短，避免「项目」抢先命中「项目经历」。
SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "basics": ("基本信息", "个人信息", "联系方式", "个人资料", "基本资料"),
    "summary": ("自我评价", "个人简介", "个人总结", "个人概述", "自我介绍", "个人优势", "简介", "概述"),
    "experience": ("工作经历", "工作经验", "职业经历", "实习经历", "工作履历", "职业履历"),
    "project": ("项目经历", "项目经验", "主要项目", "项目"),
    "education": ("教育经历", "教育背景", "学历背景", "教育"),
    "skills": ("专业技能", "技能特长", "技能清单", "技术栈", "技能"),
}
_ALIASES = sorted(
    ((alias, section) for section, aliases in SECTION_ALIASES.items() for alias in aliases),
    key=lambda pair: len(pair[0]),
    reverse=True,
)
# 「技术栈：...」常是项目条目的字段而不是章节标题；只允许它单独成行时当 skills 标题。
_NO_INLINE_ALIASES = {"技术栈"}
_SECTION_LABELS = {
    "experience": "工作经历",
    "project": "项目经历",
    "education": "教育经历",
    "skills": "技能",
}

# 职位/组织/学校/学历词只用于把一行拆成字段，不做语义判断；改词表会改变解析结果。
_ROLE_KEYWORDS = (
    "工程师", "开发", "经理", "设计师", "产品", "运营", "分析师", "架构师",
    "主管", "专员", "实习生", "顾问", "总监", "负责人", "研究员", "技术专家",
    "测试", "运维", "算法", "前端", "后端", "全栈", "数据", "销售", "编辑",
)
_ORG_KEYWORDS = (
    "公司", "集团", "科技", "有限", "银行", "医院", "学校", "大学", "研究院",
    "事务所", "工作室", "中心", "部门", "事业部",
)
_SCHOOL_KEYWORDS = ("大学", "学院", "学校", "中学", "高中", "研究院", "职业技术学院", "职业学院")
_DEGREE_KEYWORDS = sorted(
    ("博士研究生", "硕士研究生", "本科", "硕士", "博士", "专科", "大专", "学士", "研究生", "中专", "高中"),
    key=len,
    reverse=True,
)
# 城市只用于「现居/城市」留空时的兜底识别；不做行政区划推断。
_CITY_NAMES = (
    "北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "西安", "苏州",
    "天津", "重庆", "长沙", "郑州", "青岛", "合肥", "厦门", "福州", "济南", "大连",
    "宁波", "无锡", "珠海", "东莞", "佛山", "沈阳", "哈尔滨", "昆明", "南昌", "贵阳",
    "南宁", "兰州", "太原", "石家庄", "乌鲁木齐", "海口", "三亚", "香港", "澳门", "台北",
)

# 这些 2–4 字词常出现在简历顶部但不是姓名；宁可姓名留空，也不把人名填成「五年」。
_NON_NAME_WORDS = {
    "五年", "四年", "三年", "两年", "一年", "本科", "硕士", "博士", "大专", "研究生",
    "男", "女", "已婚", "未婚", "党员", "团员", "在职", "离职", "应届",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d(?:[\s\-]?\d){8}(?!\d)")
# 日期区间：2021.03-至今 / 2015-2019 / 2021年3月-2023年6月；只认完整区间，不认单个年份。
_PERIOD_RE = re.compile(
    r"(?:19|20)\d{2}\s*(?:[.\-/年]\s*\d{1,2}\s*月?)?\s*"
    r"(?:-|–|—|~|至|到)\s*"
    r"(?:(?:19|20)\d{2}\s*(?:[.\-/年]\s*\d{1,2}\s*月?)?|至今|现在|今|present|Present)"
)
_NAME_LABEL_RE = re.compile(r"^(?:姓\s*名|名\s*字)\s*[:：]\s*(.+)$")
_TITLE_LABEL_RE = re.compile(
    r"^(?:求职意向|期望职位|目标职位|目标岗位|应聘职位|应聘岗位|职位|岗位)\s*[:：]\s*(.+)$"
)
_CITY_LABEL_RE = re.compile(
    r"^(?:所在城市|现居城市|现居地|现居|所在地区|城市|地址)\s*[:：]\s*(.+)$"
)
_TECH_LABEL_RE = re.compile(r"^(?:技术栈|技术|使用技术|开发环境)\s*[:：]\s*(.+)$")

_LIST_PREFIX = re.compile(r"^[\s#>*\-–—•·]+")
_NUMBER_PREFIX = re.compile(r"^(?:[一二三四五六七八九十]+[、.．]|\d{1,2}[、.．)）])\s*")
_BRACKET_WRAP = re.compile(r"^[【\[（(]\s*(.*?)\s*[】\]）)]$")
_BULLET_PREFIX = re.compile(r"^(?:[\-–—•·*]+\s*|\d{1,2}[、.．)）]\s*|[（(]\d{1,2}[）)]\s*)")


def _clean_title(line: str) -> str:
    """去掉标题前的列表符号/序号/整行括号与尾注，只留章节名。"""
    text = line.strip()
    text = _LIST_PREFIX.sub("", text)
    text = _NUMBER_PREFIX.sub("", text)
    wrapped = _BRACKET_WRAP.match(text)
    if wrapped:
        text = wrapped.group(1).strip()
    # 「工作经历（倒序）」这类尾注只保留章节名，避免把说明当成正文。
    text = re.sub(r"[（(][^）)]*[）)]\s*$", "", text).strip()
    return text


def _match_section(line: str) -> tuple[str | None, str | None]:
    """识别章节标题，返回 (section, 同行正文)；同行正文支持「技能：Python」。"""
    text = _clean_title(line)
    if not text or len(text) > 60:
        return None, None
    for alias, section in _ALIASES:
        if text == alias:
            return section, None
        if text.startswith(alias) and alias not in _NO_INLINE_ALIASES:
            rest = text[len(alias):]
            if rest[:1] in " :：-—·|":
                return section, rest.lstrip(" :：-—·|").strip() or None
    return None, None


def _split_sections(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    """按章节标题切段；标题前的行进入 preamble，供姓名/联系方式识别。"""
    sections: dict[str, list[str]] = {key: [] for key in SECTION_ALIASES}
    preamble: list[str] = []
    current: str | None = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        section, inline = _match_section(line)
        if section is not None:
            # 「简介：」「项目：」等字段常出现在项目/经历条目内部，不能当成章节切换；
            # 只有真正的「个人简介/自我评价」等长标题才切段。
            field_like_summary = (
                section == "summary"
                and inline is not None
                and current in ("project", "experience")
                and not line.startswith(("个人简介", "自我评价", "个人总结", "个人概述", "自我介绍", "个人优势"))
            )
            if field_like_summary:
                sections[current].append(line)
                continue
            current = section
            if inline:
                sections[section].append(inline)
            continue
        (sections[current] if current else preamble).append(line)
    return preamble, sections


def _is_bullet(line: str) -> bool:
    """行首有项目符号/序号即视为描述行，不再当作条目标题。"""
    return bool(_BULLET_PREFIX.match(line.strip()))


def _extract_period(text: str) -> str:
    """取第一个完整日期区间；没有区间返回空串，不把单个年份当经历时间。"""
    match = _PERIOD_RE.search(text)
    return re.sub(r"\s+", " ", match.group(0)).strip() if match else ""


def _remove_period(text: str) -> str:
    return _PERIOD_RE.sub(" ", text).strip(" ·-—|")


def _looks_like_role(text: str) -> bool:
    return any(keyword in text for keyword in _ROLE_KEYWORDS)


def _split_org_role(text: str) -> tuple[str, str]:
    """把「公司 职位」拆成 (company, role)；拆不出时宁可只填一边。"""
    text = text.strip(" ·-—|")
    tokens = [
        part.strip()
        for part in re.split(r"\s{2,}|[|｜/]|\s+[-—–]\s+|·", text)
        if part.strip()
    ]
    if len(tokens) == 1:
        tokens = [part for part in text.split() if part]
    if len(tokens) >= 2:
        # 少数简历写成「职位 公司」；第一个像职位、第二个不像时交换。
        if _looks_like_role(tokens[0]) and not _looks_like_role(tokens[1]):
            return tokens[1], tokens[0]
        return tokens[0], " ".join(tokens[1:])
    for keyword in _ROLE_KEYWORDS:
        index = text.find(keyword)
        if index > 0:
            return text[:index].strip(" ·-—|"), text[index:].strip()
    return text, ""


def _split_education(text: str) -> tuple[str, str, str]:
    """把教育条目拆成 (school, degree, major)；找不到学校关键词时 school 留空。"""
    text = text.strip(" ·-—|")
    school = ""
    match = re.search(r"^(.+?(?:大学|学院|学校|中学|高中|研究院|职业技术学院|职业学院))", text)
    if match:
        school = match.group(1).strip()
        text = text[match.end():].strip(" ·-—|")
    degree = ""
    for keyword in _DEGREE_KEYWORDS:
        index = text.find(keyword)
        if index >= 0:
            degree = keyword
            text = (text[:index] + " " + text[index + len(keyword):]).strip(" ·-—|")
            break
    major = re.split(r"主修课程|主要课程|核心课程", text)[0].strip(" ·-—|")
    major = re.sub(r"[（(]\s*[)）]", "", major).strip()
    return school, degree, major


def _split_tags(raw: str) -> list[str]:
    """技能按常见中英文分隔符切分；保留「Spring Boot」这类词内单空格。"""
    text = _BULLET_PREFIX.sub("", raw.strip())
    for separator in ("、", "，", ",", ";", "；", "/", "|", "｜", "·", "•", "\t"):
        text = text.replace(separator, "\n")
    text = re.sub(r"\s{2,}", "\n", text)
    return [part.strip(" .。") for part in text.split("\n") if part.strip(" .。")]


def _clean_bullets(lines: list[str]) -> list[str]:
    bullets = []
    for line in lines:
        text = _BULLET_PREFIX.sub("", line.strip()).strip()
        if text:
            bullets.append(text)
    return bullets


def _is_entry_header(line: str, kind: str) -> bool:
    """判断一行是否像新条目的标题；宁可多拆，让用户在 draft 里合并。"""
    text = line.strip()
    if _is_bullet(text):
        return False
    if _TECH_LABEL_RE.match(text):
        # 「技术栈：...」是项目条目的字段，不是新项目标题。
        return False
    if _extract_period(text):
        return True
    if len(text) > 40:
        return False
    if kind == "project":
        return True
    if kind == "education":
        return any(keyword in text for keyword in _SCHOOL_KEYWORDS + _DEGREE_KEYWORDS) or len(text) <= 30
    return any(keyword in text for keyword in _ORG_KEYWORDS + _ROLE_KEYWORDS) or len(text) <= 30


def _group_entries(lines: list[str], kind: str) -> list[list[str]]:
    """把章节正文拆成条目：标题行 + 其后的描述行。

    新条目只在「当前行不像项目符号」且（上一行是项目符号或刚过空行）时开始，
    避免把同一职位下的两行标题拆成两条；没有分隔的连续文本会并成一条。
    """
    entries: list[list[str]] = []
    current: list[str] = []
    boundary = False
    for raw in lines:
        line = raw.strip()
        if not line:
            boundary = bool(current)
            continue
        # 连续两条都带日期区间时也要拆开：常见于没有描述行的“公司+时间”列表。
        dated_pair = (
            len(current) == 1
            and bool(_extract_period(current[0]))
            and bool(_extract_period(line))
        )
        starts_new = (
            bool(current)
            and not _is_bullet(line)
            and _is_entry_header(line, kind)
            and (
                _is_bullet(current[-1])
                or boundary
                or dated_pair
                # 项目名行常带日期区间；PDF 没有空行/项目符号时也要切开两个项目。
                or (kind == "project" and bool(_extract_period(line)))
            )
        )
        if starts_new:
            entries.append(current)
            current = [line]
        else:
            current.append(line)
        boundary = False
    if current:
        entries.append(current)
    return entries


def _parse_experience(lines: list[str]) -> list[dict]:
    result = []
    for entry in _group_entries(lines, "experience"):
        header, rest = entry[0], entry[1:]
        if _is_bullet(header):
            # 没有独立标题行：整段当描述，避免把一条成就误当公司/职位。
            bullets = _clean_bullets(entry)
            if bullets:
                result.append({"company": "", "role": "", "period": "", "bullets": bullets})
            continue
        period = _extract_period(header)
        company, role = _split_org_role(_remove_period(header))
        bullets = _clean_bullets(rest)
        if company or role or period or bullets:
            result.append({"company": company, "role": role, "period": period, "bullets": bullets})
    return result


def _parse_projects(lines: list[str]) -> list[dict]:
    result = []
    for entry in _group_entries(lines, "project"):
        header, rest = entry[0], entry[1:]
        if _is_bullet(header) or _TECH_LABEL_RE.match(header):
            continue
        period = _extract_period(header)
        name = _remove_period(header).strip(" ·-—|")
        tech: list[str] = []
        bullets: list[str] = []
        # PDF 常把「技术栈：...」折成多行；后续以序号/项目符号开头的短行继续算技术栈，
        # 直到遇到「简介：」「具体内容：」等描述标签或正常描述句。
        in_tech = False
        for line in rest:
            match = _TECH_LABEL_RE.match(line)
            if match:
                tech.extend(_split_tags(match.group(1)))
                in_tech = True
                continue
            if in_tech and _BULLET_PREFIX.match(line) and not re.search(r"[：:]", line):
                tech.extend(_split_tags(_BULLET_PREFIX.sub("", line)))
                in_tech = False
                continue
            in_tech = False
            bullets.append(line)
        bullets = _clean_bullets(bullets)
        if name or bullets or tech:
            result.append({"name": name, "period": period, "tech": tech, "bullets": bullets})
    return result


def _parse_education(lines: list[str]) -> list[dict]:
    result = []
    for entry in _group_entries(lines, "education"):
        # 教育条目常见「学校一行、专业/学历一行」，先合并再拆字段。
        text = " ".join(entry)
        period = _extract_period(text)
        school, degree, major = _split_education(_remove_period(text))
        if school or degree or major or period:
            result.append({"school": school, "degree": degree, "major": major, "period": period})
    return result


def _looks_like_name(token: str) -> bool:
    """中文姓名保守识别：2–4 个汉字，且不是章节名/职位/城市。"""
    if not 2 <= len(token) <= 4:
        return False
    if not all("\u4e00" <= char <= "\u9fff" for char in token):
        return False
    if token in {alias for alias, _section in _ALIASES}:
        return False
    if token in _NON_NAME_WORDS:
        return False
    if any(keyword in token for keyword in _ROLE_KEYWORDS):
        return False
    if token in _CITY_NAMES:
        return False
    return True


def _first_name(value: str) -> str:
    for token in re.split(r"[\s|｜·/、,，]+", value):
        token = token.strip()
        if _looks_like_name(token):
            return token
    return ""


def _looks_like_title(line: str) -> bool:
    text = line.strip()
    if not text or len(text) > 30:
        return False
    if _EMAIL_RE.search(text) or _PHONE_RE.search(text):
        return False
    if _NAME_LABEL_RE.match(text) or _CITY_LABEL_RE.match(text):
        return False
    # 「5 年后端开发经验」是描述，不是求职意向。
    if any(marker in text for marker in ("经验", "年", "负责", "熟悉", "精通")):
        return False
    return any(keyword in text for keyword in _ROLE_KEYWORDS)


def _find_basics(preamble: list[str], sections: dict[str, list[str]]) -> dict:
    """从标题前的行和「基本信息」章节提取 basics；识别不到就不写该字段。"""
    pool = preamble + sections["basics"]
    basics: dict = {}

    name = ""
    for line in pool:
        match = _NAME_LABEL_RE.match(line)
        if match:
            name = _first_name(match.group(1)) or match.group(1).strip()
            if name:
                break
    if not name:
        for line in pool:
            if _EMAIL_RE.search(line) or _PHONE_RE.search(line):
                continue
            for token in re.split(r"[\s|｜·/、,，]+", line):
                if _looks_like_name(token):
                    name = token
                    break
            if name:
                break
    if name:
        basics["name"] = name

    title = ""
    for line in pool:
        match = _TITLE_LABEL_RE.match(line)
        if match:
            title = match.group(1).strip()
            break
    if not title:
        for line in pool:
            if _looks_like_title(line):
                title = line.strip()
                break
    if title:
        basics["title"] = title

    text = "\n".join(pool)
    email = _EMAIL_RE.search(text)
    if email:
        basics["email"] = email.group(0)
    phone = _PHONE_RE.search(text)
    if phone:
        basics["phone"] = re.sub(r"\s+", "", phone.group(0))

    city = ""
    for line in pool:
        match = _CITY_LABEL_RE.match(line)
        if match:
            city = match.group(1).strip()
            break
    if not city:
        for line in pool:
            if len(line) <= 20 and any(city_name in line for city_name in _CITY_NAMES):
                city = next(city_name for city_name in _CITY_NAMES if city_name in line)
                break
    if city:
        basics["city"] = city
    return basics


def _build_warnings(basics: dict, sections: dict[str, list[str]]) -> list[str]:
    """提示缺失项与“草稿需人工核对”，不把缺失当成错误阻止生成。"""
    warnings = []
    if not basics.get("name"):
        warnings.append("未识别到姓名")
    if not basics.get("email") and not basics.get("phone"):
        warnings.append("未识别到邮箱或电话")
    for section, label in _SECTION_LABELS.items():
        if not sections[section]:
            warnings.append(f"未识别到{label}")
    warnings.append("草稿由 OCR 文本按规则拆分，请逐条核对事实后再确认")
    return warnings


def parse_resume_text(text: str) -> tuple[list[tuple[str, dict]], list[str]]:
    """把文本解析为 (item_type, data) 列表与警告；纯函数，不碰数据库。

    item_type 与 data 形状沿用 ResumeItem/渲染投影现有约定：
    basics{name,title,city,email,phone}、summary{text}、
    experience{company,role,period,bullets}、project{name,period,tech,bullets}、
    education{school,degree,major,period}、skills{skills}。
    """
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in normalized.split("\n")]
    preamble, sections = _split_sections(lines)
    basics = _find_basics(preamble, sections)

    items: list[tuple[str, dict]] = []
    if basics:
        items.append(("basics", basics))

    summary_lines = _clean_bullets(sections["summary"])
    if summary_lines:
        items.append(("summary", {"text": "\n".join(summary_lines)}))

    items.extend(("experience", entry) for entry in _parse_experience(sections["experience"]))
    items.extend(("project", entry) for entry in _parse_projects(sections["project"]))
    items.extend(("education", entry) for entry in _parse_education(sections["education"]))

    skills = _split_tags("、".join(sections["skills"]))
    if skills:
        items.append(("skills", {"skills": skills}))

    return items, _build_warnings(basics, sections)


def create_resume_draft_from_text(
    db: Session, owner: str, text: str, title_hint: str = ""
) -> tuple:
    """解析文本并落成一份新简历草稿；解析不出任何条目时不写任何行。

    返回 (resume, version, warnings)。version 固定为新建的 draft 第 1 版；
    本函数不确认、不改已有简历，调用方负责把版本号返回给前端。
    """
    items, warnings = parse_resume_text(text)
    if not items:
        raise ValueError("resume_structure_empty")

    name = next(
        (data.get("name") for item_type, data in items if item_type == "basics" and data.get("name")),
        "",
    )
    title = f"{name or title_hint.strip() or '简历'}（OCR 草稿）"
    resume = create_resume(db, owner, title)
    version = resume.versions[0]
    for position, (item_type, data) in enumerate(items):
        version.items.append(
            ResumeItem(
                owner_id=owner,
                item_type=item_type,
                data=data,
                position=position,
                visible=True,
            )
        )
    db.commit()
    db.refresh(version)
    return resume, version, warnings
