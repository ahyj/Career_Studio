"""简历能力增强的模板迁移：3 套旧模板新增 v2 + 3 套新模板（共 6 套可选）。

为什么新增版本而不是改旧行：模板版本发布后不可原地修改（docs/02 §4.17 不变量），
已生成的 PDF 靠“简历版本 + 模板版本”复现历史；改动 v1 的 HTML/CSS 会让历史文档
渲染出与当初不同的版式。所以旧 v1 行内容零改动，新增 v2 承载 layout 感知版式。

为什么 v2 才算“版式可配”：v1 的模块顺序/小标题写死在 HTML 里；v2 统一遍历
layout.sections（顺序/小标题来自 project_resume 投影），并用 body 上的 CSS 变量
（--accent / --line / --line-width）承接用户配色与分隔线，模板不再自己决定顺序。

为什么 0018 还要插入 现代简约/优雅知性/开放两栏 三套新模板：用户 2026-11-01 明确
要求每个模板 6 套可选（docs/05 原规划只到 3 套，属提前实现）；版式借鉴参考项目
D:\resume-builder，但只借鉴视觉思路，HTML/CSS 为本项目重写，且只用系统字体、
不含 script/外部字体/网络请求。

downgrade 只删 0018 插入的行；若已有 documents 引用新版本，外键会阻止删除——
这是有意的保护，回滚不应悄悄破坏已生成 PDF 的历史引用。
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"

# 固定 UUID：延续 0007/0014 的编号习惯（模板 0001–0006、版本 0011 起），
# 测试与前端可直接引用，不依赖运行期随机 ID。
CLASSIC_TEMPLATE_ID = "00000000-0000-4000-8000-000000000001"
MODERN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000002"
COMPACT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000003"
CLASSIC_V2_VERSION_ID = "00000000-0000-4000-8000-000000000021"
MODERN_V2_VERSION_ID = "00000000-0000-4000-8000-000000000022"
COMPACT_V2_VERSION_ID = "00000000-0000-4000-8000-000000000023"

MODERN_CLEAN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000004"
ELEGANT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000005"
OPEN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000006"
MODERN_CLEAN_VERSION_ID = "00000000-0000-4000-8000-000000000024"
ELEGANT_VERSION_ID = "00000000-0000-4000-8000-000000000025"
OPEN_VERSION_ID = "00000000-0000-4000-8000-000000000026"

# 所有模板共用的模块渲染宏：先按 section.key 分支，再由各模板决定放在单栏还是
# 左/右栏遍历。分支只读投影字段，不在模板里猜 JSON 结构。
# 参数显式传 sections，避免依赖 Jinja 宏对模板上下文可见性（不同版本行为不同）。
_SECTION_MACRO = """{% macro render_section(section, sections) %}
    {% if section.key == 'summary' and sections.summary %}
    <section class="block"><h2>{{ section.title }}</h2><p class="summary-text">{{ sections.summary }}</p></section>
    {% elif section.key == 'experience' and sections.experience %}
    <section class="block"><h2>{{ section.title }}</h2>
      {% for item in sections.experience %}<article class="item">
        <div class="row"><strong>{{ item.organization }}</strong><span class="meta">{{ item.period }}</span></div>
        <div class="role">{{ item.title }}</div>
        {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
      </article>{% endfor %}
    </section>
    {% elif section.key == 'projects' and sections.projects %}
    <section class="block"><h2>{{ section.title }}</h2>
      {% for item in sections.projects %}<article class="item">
        <div class="row"><strong>{{ item.name }}</strong><span class="meta">{{ item.period }}</span></div>
        {% if item.tech %}<div class="role">{{ item.tech }}</div>{% endif %}
        {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
      </article>{% endfor %}
    </section>
    {% elif section.key == 'education' and sections.education %}
    <section class="block"><h2>{{ section.title }}</h2>
      {% for item in sections.education %}<article class="item">
        <div class="row"><strong>{{ item.school }}</strong><span class="meta">{{ item.period }}</span></div>
        <div class="role">{{ item.degree }}{% if item.major %} · {{ item.major }}{% endif %}</div>
      </article>{% endfor %}
    </section>
    {% elif section.key == 'skills' and sections.skills %}
    <section class="block"><h2>{{ section.title }}</h2>
      <div class="skills">{% for skill in sections.skills %}<span class="tag">{{ skill }}</span>{% endfor %}</div>
    </section>
    {% elif section.key == 'honors' and sections.honors %}
    <section class="block"><h2>{{ section.title }}</h2>
      {% for item in sections.honors %}<article class="item">
        <div class="row"><strong>{{ item.title }}</strong><span class="meta">{{ item.period }}</span></div>
        {% if item.description %}<div class="role">{{ item.description }}</div>{% endif %}
      </article>{% endfor %}
    </section>
    {% endif %}
{% endmacro %}"""

# 单栏模板的遍历方式：直接按 layout.sections 顺序输出。
_SINGLE_LOOP = """
  {% for section in layout.sections %}{{ render_section(section, sections) }}{% endfor %}"""

# 双栏模板：左右栏各自按 layout.sections 顺序过滤遍历，模块先后仍由用户排序决定。
_TWO_COLUMN_BODY = """
  <div class="layout">
    <aside class="side">
      {% for section in layout.sections %}{% if section.key in ['skills', 'education', 'honors'] %}{{ render_section(section, sections) }}{% endif %}{% endfor %}
    </aside>
    <main class="main">
      {% for section in layout.sections %}{% if section.key in ['summary', 'experience', 'projects'] %}{{ render_section(section, sections) }}{% endif %}{% endfor %}
    </main>
  </div>"""

_CLASSIC_HEADER = """
  <header>
    <div class="head-text">
      <h1>{{ basics.name }}</h1>
      <div class="subtitle">{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}</div>
    </div>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
  </header>"""

_PLAIN_HEADER = """
  <header>
    <div class="head-text">
      <h1>{{ basics.name }}</h1>
      <div class="subtitle">{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}</div>
    </div>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
  </header>"""

_MODERN_HEADER = """
  <header>
    <div class="head-text">
      <h1>{{ basics.name }}</h1>
      {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
    </div>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
  </header>
  <div class="body">"""

_ELEGANT_HEADER = """
  <header>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
    <h1>{{ basics.name }}</h1>
    {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
    {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
  </header>"""

_OPEN_BODY = """
  <div class="layout">
    <aside class="side">
      {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
      <h1>{{ basics.name }}</h1>
      {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
      {% for section in layout.sections %}{% if section.key in ['skills', 'education', 'honors'] %}{{ render_section(section, sections) }}{% endif %}{% endfor %}
    </aside>
    <main class="main">
      {% for section in layout.sections %}{% if section.key in ['summary', 'experience', 'projects'] %}{{ render_section(section, sections) }}{% endif %}{% endfor %}
    </main>
  </div>"""


def _html(body: str) -> str:
    """拼出模板骨架：head 注入模板 CSS，body 带 layout 变量与分隔线开关类。

    分隔线统一放 body 的 lines 类：单栏/双栏都只写一份 CSS 分支，模板里不用
    每处 h2 都判断 show_lines；--line-width 为 0 时服务端已把 show_lines 置 False。
    """
    return (
        '<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8"><style>{{ css | safe }}</style></head>\n'
        + _SECTION_MACRO
        + '<body class="{% if layout.show_lines %}lines{% endif %}" '
        'style="--accent:{{ layout.title_color }};--line:{{ layout.line_color }};--line-width:{{ layout.line_width }}px">\n'
        + body
        + "\n</body></html>"
    )


# ---- 经典单栏 v2：沿用 v1 的稳重单栏，模块顺序/配色/分隔线可配 ----
CLASSIC_V2_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 6mm; }
h1 { font-size: 21pt; margin: 0 0 2mm; letter-spacing: .5pt; color: var(--accent); }
.subtitle { color: #4b5563; font-size: 10pt; }
h2 { font-size: 12pt; margin: 0 0 2mm; padding-bottom: 1mm; color: var(--accent); }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
.block { margin-top: 5mm; }
article { margin-bottom: 3.5mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .5mm 0 1mm; }
.meta { color: #6b7280; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 5mm; padding: 0; }
li { margin-bottom: .8mm; }
.skills { display: flex; flex-wrap: wrap; gap: 2mm 4mm; }
.tag { background: #f3f4f6; border-radius: 2mm; padding: .6mm 2mm; }
.summary-text { margin: 0; }
.photo { width: 24mm; height: 30mm; object-fit: cover; border: 1px solid var(--line); flex: 0 0 auto; }
.photo.round { width: 26mm; height: 26mm; border-radius: 50%; }
"""

# ---- 现代双栏 v2：沿用 v1 的左窄右宽，颜色/分隔线跟着 layout 走 ----
MODERN_V2_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 6mm; margin-bottom: 3mm; }
h1 { font-size: 21pt; margin: 0 0 2mm; letter-spacing: .5pt; color: var(--accent); }
.subtitle { color: #4b5563; font-size: 10pt; }
.photo { width: 24mm; height: 30mm; object-fit: cover; border: 1px solid var(--line); flex: 0 0 auto; }
.photo.round { width: 26mm; height: 26mm; border-radius: 50%; }
.layout { display: grid; grid-template-columns: 62mm 1fr; gap: 7mm; }
.side { color: #374151; }
.side h2 { font-size: 11.5pt; margin: 4mm 0 2mm; padding-bottom: 1mm; color: var(--accent); }
.main h2 { font-size: 12pt; margin: 0 0 2mm; padding-bottom: 1mm; color: var(--accent); }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
.block { margin-bottom: 4mm; }
article { margin-bottom: 3.5mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .5mm 0 1mm; }
.meta { color: #6b7280; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 5mm; padding: 0; }
li { margin-bottom: .8mm; }
.skills { display: flex; flex-wrap: wrap; gap: 2mm 4mm; }
.tag { background: #f3f4f6; border-radius: 2mm; padding: .6mm 2mm; }
.summary-text { margin: 0; }
"""

# ---- 技术紧凑版 v2：窄页边距感、左侧色条标题，适合技术岗一页内 ----
COMPACT_V2_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10pt; line-height: 1.45; color: #1f2937; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 6mm; border-left: 3.5mm solid var(--accent); padding-left: 4mm; margin-bottom: 3mm; }
h1 { font-size: 19pt; margin: 0 0 1.2mm; letter-spacing: .4pt; color: var(--accent); }
.subtitle { color: #4b5563; font-size: 9.5pt; }
h2 { font-size: 10.5pt; margin: 0; padding-left: 2.5mm; border-left: 1.2mm solid var(--accent); color: var(--accent); letter-spacing: .5pt; }
.block { margin-top: 4mm; }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line); padding-bottom: 1mm; }
article { margin-bottom: 2.6mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .3mm 0 .8mm; font-size: 9.5pt; }
.meta { color: #6b7280; font-size: 9pt; white-space: nowrap; }
ul { margin: .8mm 0 0 4.5mm; padding: 0; }
li { margin-bottom: .5mm; }
.skills { display: flex; flex-wrap: wrap; gap: 1.6mm 2.2mm; }
.tag { background: #eef2f1; color: var(--accent); border: .2mm solid var(--line); border-radius: 1mm; padding: .3mm 1.6mm; font-size: 9pt; }
.summary-text { margin: 0; }
.photo { width: 22mm; height: 28mm; object-fit: cover; border: 1px solid var(--line); flex: 0 0 auto; }
.photo.round { width: 24mm; height: 24mm; border-radius: 50%; }
"""

# ---- 现代简约（新增）：整块色条头部 + 时间线正文 ----
MODERN_CLEAN_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
header { display: flex; justify-content: space-between; align-items: center; gap: 6mm; background: var(--accent); color: #ffffff; padding: 7mm 8mm; }
h1 { font-size: 24pt; margin: 0 0 1.5mm; color: #ffffff; letter-spacing: 1pt; }
.subtitle { color: rgba(255, 255, 255, .92); font-size: 10.5pt; }
.contact { color: rgba(255, 255, 255, .9); font-size: 9.5pt; margin-top: 1.5mm; }
.photo { width: 24mm; height: 30mm; object-fit: cover; border: 2px solid #ffffff; flex: 0 0 auto; }
.photo.round { width: 26mm; height: 26mm; border-radius: 50%; }
.body { padding-top: 6mm; }
.block { margin-bottom: 5mm; }
h2 { font-size: 12pt; margin: 0 0 2.5mm; padding-bottom: 1.2mm; color: var(--accent); }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
.item { position: relative; padding-left: 5mm; margin-bottom: 3.5mm; border-left: 1px solid var(--line); break-inside: avoid; }
.item::before { content: ""; position: absolute; left: -1.1mm; top: 1.6mm; width: 2mm; height: 2mm; border-radius: 50%; background: var(--accent); }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .5mm 0 1mm; }
.meta { color: #6b7280; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 4mm; padding: 0; }
li { margin-bottom: .8mm; }
.skills { display: flex; flex-wrap: wrap; gap: 2mm 3mm; }
.tag { background: rgba(0, 0, 0, .05); color: var(--accent); border-radius: 4mm; padding: .6mm 2.6mm; font-size: 9.5pt; }
.summary-text { margin: 0; }
"""

# ---- 优雅知性（新增）：居中排版、细线、宽字距 ----
ELEGANT_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "SimSun", "Microsoft YaHei", serif; font-size: 10.5pt; line-height: 1.62; color: #333333; }
header { text-align: center; padding-bottom: 4mm; }
h1 { font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 25pt; font-weight: 500; margin: 0 0 2mm; letter-spacing: 6pt; color: var(--accent); }
.subtitle { color: #666666; font-size: 11pt; }
.contact { color: #777777; font-size: 9.5pt; margin-top: 1.5mm; }
.photo { display: block; width: 26mm; height: 32mm; object-fit: cover; margin: 0 auto 3mm; border: 1px solid var(--line); }
.photo.round { width: 28mm; height: 28mm; border-radius: 50%; }
.block { margin-bottom: 5mm; }
h2 { font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 12pt; text-align: center; margin: 0 0 2.5mm; padding-bottom: 1.5mm; color: var(--accent); letter-spacing: 2pt; }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
article { margin-bottom: 3.5mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #555555; margin: .5mm 0 1mm; }
.meta { color: #888888; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 5mm; padding: 0; }
li { margin-bottom: .8mm; }
.skills { display: flex; flex-wrap: wrap; justify-content: center; gap: 2mm 4mm; color: #555555; }
.tag { border-bottom: .3mm solid var(--line); padding: 0 1mm .3mm; }
.summary-text { text-align: center; max-width: 150mm; margin: 0 auto; }
"""

# ---- 开放两栏（新增）：左侧深色信息栏 + 右侧正文 ----
OPEN_CSS = """
@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
.layout { display: grid; grid-template-columns: 62mm 1fr; }
.side { background: var(--accent); color: #ffffff; padding: 12mm 7mm; min-height: 240mm; }
.side h1 { font-size: 20pt; margin: 0 0 1.5mm; color: #ffffff; letter-spacing: .5pt; }
.side .subtitle { color: rgba(255, 255, 255, .92); font-size: 10pt; }
.side .contact { color: rgba(255, 255, 255, .9); font-size: 9.5pt; margin-top: 3mm; word-break: break-all; }
.main { padding: 12mm 9mm; }
.main h2 { font-size: 12pt; margin: 0 0 2.5mm; padding-bottom: 1.2mm; color: var(--accent); }
.side h2 { font-size: 11pt; margin: 6mm 0 2mm; padding-bottom: 1mm; color: #ffffff; }
.lines .side h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
.lines .main h2 { border-bottom: var(--line-width, 1px) solid var(--line); }
.block { margin-bottom: 4mm; }
article { margin-bottom: 3.5mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .5mm 0 1mm; }
.side .role, .side .meta { color: rgba(255, 255, 255, .85); }
.meta { color: #6b7280; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 5mm; padding: 0; }
li { margin-bottom: .8mm; }
.side section .block { margin-bottom: 3mm; }
.side section b, .side section strong { color: #ffffff; }
.skills { display: flex; flex-wrap: wrap; gap: 2mm 3mm; }
.side .tag { background: rgba(255, 255, 255, .16); color: #ffffff; border-radius: 1mm; padding: .5mm 2mm; font-size: 9.5pt; }
.main .tag { background: #f3f4f6; border-radius: 2mm; padding: .6mm 2mm; }
.summary-text { margin: 0; }
.photo { display: block; width: 26mm; height: 32mm; object-fit: cover; margin: 0 auto 4mm; border: 2px solid #ffffff; }
.photo.round { width: 28mm; height: 28mm; border-radius: 50%; }
"""

CLASSIC_V2_HTML = _html(_CLASSIC_HEADER + _SINGLE_LOOP)
MODERN_V2_HTML = _html(_PLAIN_HEADER + _TWO_COLUMN_BODY)
COMPACT_V2_HTML = _html(_CLASSIC_HEADER + _SINGLE_LOOP)
MODERN_CLEAN_HTML = _html(_MODERN_HEADER + _SINGLE_LOOP + "\n  </div>")
ELEGANT_HTML = _html(_ELEGANT_HEADER + _SINGLE_LOOP)
OPEN_HTML = _html(_OPEN_BODY)

# 分页保护：小标题必须和紧随其后的第一条内容同页，否则分页会把标题单独留在页尾。
# 用 page-break-after 而不是 break-after：Chromium 打印对前者兼容更稳。
_PAGINATION_CSS = "\nh2 { page-break-after: avoid; }\n"


def _version_rows() -> list[dict]:
    """6 条模板版本种子：3 条旧模板 v2 + 3 条新模板 v1，全部已发布。"""
    created = datetime(2026, 11, 1, tzinfo=timezone.utc)
    return [
        {"id": CLASSIC_V2_VERSION_ID, "template_id": CLASSIC_TEMPLATE_ID, "number": 2, "layout": "single_column", "html": CLASSIC_V2_HTML, "css": CLASSIC_V2_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
        {"id": MODERN_V2_VERSION_ID, "template_id": MODERN_TEMPLATE_ID, "number": 2, "layout": "two_column", "html": MODERN_V2_HTML, "css": MODERN_V2_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
        {"id": COMPACT_V2_VERSION_ID, "template_id": COMPACT_TEMPLATE_ID, "number": 2, "layout": "compact", "html": COMPACT_V2_HTML, "css": COMPACT_V2_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
        {"id": MODERN_CLEAN_VERSION_ID, "template_id": MODERN_CLEAN_TEMPLATE_ID, "number": 1, "layout": "modern", "html": MODERN_CLEAN_HTML, "css": MODERN_CLEAN_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
        {"id": ELEGANT_VERSION_ID, "template_id": ELEGANT_TEMPLATE_ID, "number": 1, "layout": "elegant", "html": ELEGANT_HTML, "css": ELEGANT_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
        {"id": OPEN_VERSION_ID, "template_id": OPEN_TEMPLATE_ID, "number": 1, "layout": "open", "html": OPEN_HTML, "css": OPEN_CSS + _PAGINATION_CSS, "published": True, "created_at": created},
    ]


def upgrade():
    """插入 3 套新模板 + 6 条已发布版本；旧 v1 模板行完全不动。"""
    created = datetime(2026, 11, 1, tzinfo=timezone.utc)
    op.bulk_insert(
        sa.table(
            "templates",
            sa.column("id", sa.String),
            sa.column("name", sa.String),
            sa.column("description", sa.Text),
            sa.column("created_at", sa.DateTime(timezone=True)),
        ),
        [
            {"id": MODERN_CLEAN_TEMPLATE_ID, "name": "现代简约", "description": "色条头部 + 时间线正文，信息层次清晰，适合互联网岗位", "created_at": created},
            {"id": ELEGANT_TEMPLATE_ID, "name": "优雅知性", "description": "居中排版、细线与宽字距，适合教育、文职与品牌岗位", "created_at": created},
            {"id": OPEN_TEMPLATE_ID, "name": "开放两栏", "description": "左侧深色信息栏、右侧正文，联系方式与技能一眼可见", "created_at": created},
        ],
    )
    # 先插模板再插版本，满足 template_versions.template_id 外键。
    op.bulk_insert(
        sa.table(
            "template_versions",
            sa.column("id", sa.String),
            sa.column("template_id", sa.String),
            sa.column("number", sa.Integer),
            sa.column("layout", sa.String),
            sa.column("html", sa.Text),
            sa.column("css", sa.Text),
            sa.column("published", sa.Boolean),
            sa.column("created_at", sa.DateTime(timezone=True)),
        ),
        _version_rows(),
    )


def downgrade():
    """删除 0018 插入的 6 条版本与 3 套新模板，回到 0017 的 3 套模板状态。

    只删本次插入的行，不触碰旧 v1；先删版本再删模板满足外键顺序。若 documents
    已引用新版本，删除会因外键失败——回滚不应破坏历史 PDF 的模板引用。
    """
    versions = sa.table("template_versions", sa.column("id", sa.String))
    templates = sa.table("templates", sa.column("id", sa.String))
    version_ids = [row["id"] for row in _version_rows()]
    template_ids = [MODERN_CLEAN_TEMPLATE_ID, ELEGANT_TEMPLATE_ID, OPEN_TEMPLATE_ID]
    op.execute(versions.delete().where(versions.c.id.in_(version_ids)))
    op.execute(templates.delete().where(templates.c.id.in_(template_ids)))
