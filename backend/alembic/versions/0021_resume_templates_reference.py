"""简历模板扩到参考项目的 9 套版式（用户 2026-11-03 明确要求）。

为什么新增迁移而不是改 0018：模板版本发布后不可原地修改（docs/02 §4.17 不变量），
已生成的 PDF 靠“简历版本 + 模板版本”复现历史；改旧版本的 HTML/CSS 会让历史文档
渲染出与当初不同的版式。所以 0018 的 6 套 HTML/CSS 一行不动，只追加 9 套新模板。

为什么同时插 9 套新模板，而不是给旧 6 套各加一个版本：参考项目
D:\\resume-builder\\resume-builder 的 9 套是彼此独立的版式（bizblue / open / titlebg /
titlebglight / clean / classic / modern / elegant / compact），名称与旧模板也对不上
（“经典模板”≠“经典单栏”）；复用旧模板会让版本号语义混乱，历史文档也更难复现。
新模板固定 UUID 0007–0015，延续 0001–0006 的编号；版本 UUID 0011–0013、0021–0026
已被占用，本次从 0027 起递增。

为什么把旧版本 published 置 False：/api/templates 的契约是“每个模板只返回最新发布版”。
9 套新模板与旧 6 套在语义上重叠（现代简约/优雅知性/开放两栏名字都重复），若旧版仍发布，
接口会返回 15 条、前端模板墙出现重复卡片。这里只改发布标记，不改任何 html/css、不删行；
downgrade 恢复 True，保证可往返。旧模板行仍留在库里，历史 documents 的模板引用不受影响。

版式来源与改写边界：只借鉴参考项目的结构与视觉，HTML/CSS 全部按本项目的投影 context
重写——只遍历 layout.sections（顺序/小标题来自 project_resume，模板不自己排序）、
只用系统字体（微软雅黑/宋体）、无 @import/url()/script/网络请求、照片走 basics.photo
的 data URL（方形/圆形）、A4 打印分页 break-inside:avoid。配色走 body 上的
--accent / --line / --line-width 变量：参考项目写死的蓝/灰都换成“layout 变量优先、
参考色兜底”，用户改版式设置能生效。

downgrade 只删本迁移插入的 9 套模板/版本，并恢复旧版本发布标记；若 documents 已引用
新版本，外键会阻止删除——这是有意的保护，回滚不应悄悄破坏已生成 PDF 的历史引用。
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"

# 模板 UUID 0007–0015（0001–0006 已被 0007/0014/0018 三份迁移占用）。
# 版本 UUID 0027–0035（0011–0013 是旧 v1、0021–0026 是 0018 的 v2/新模板 v1）。
BIZBLUE_TEMPLATE_ID = "00000000-0000-4000-8000-000000000007"
OPEN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000008"
TITLEBG_TEMPLATE_ID = "00000000-0000-4000-8000-000000000009"
TITLEBG_LIGHT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000010"
CLEAN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000011"
CLASSIC_TEMPLATE_ID = "00000000-0000-4000-8000-000000000012"
MODERN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000013"
ELEGANT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000014"
COMPACT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000015"

BIZBLUE_VERSION_ID = "00000000-0000-4000-8000-000000000027"
OPEN_VERSION_ID = "00000000-0000-4000-8000-000000000028"
TITLEBG_VERSION_ID = "00000000-0000-4000-8000-000000000029"
TITLEBG_LIGHT_VERSION_ID = "00000000-0000-4000-8000-000000000030"
CLEAN_VERSION_ID = "00000000-0000-4000-8000-000000000031"
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000032"
MODERN_VERSION_ID = "00000000-0000-4000-8000-000000000033"
ELEGANT_VERSION_ID = "00000000-0000-4000-8000-000000000034"
COMPACT_VERSION_ID = "00000000-0000-4000-8000-000000000035"

# 旧 6 套模板：只把它们的版本发布标记关掉，行内容一律不动（历史文档复现依赖）。
OLD_TEMPLATE_IDS = [
    "00000000-0000-4000-8000-000000000001",
    "00000000-0000-4000-8000-000000000002",
    "00000000-0000-4000-8000-000000000003",
    "00000000-0000-4000-8000-000000000004",
    "00000000-0000-4000-8000-000000000005",
    "00000000-0000-4000-8000-000000000006",
]

# 模块渲染宏：先按 section.key 分支，再由各模板决定小标题样式与放置栏位。
# 分支只读投影字段，不在模板里猜 JSON 结构；sections 显式传参，避免依赖 Jinja
# 宏对上下文可见性的版本差异（0018 已踩过同一个坑）。
# section_head 的 5 种样式对应参考项目的标题写法：
#   h2    —— 经典两栏/简洁单栏/紧凑实用/现代简约/优雅知性（h2 元素 + CSS 变体）
#   bar   —— 经典模板/开放两栏（标题在上、细分隔线在下）
#   bg    —— 标题背景色（实心色块）
#   light —— 标题背景浅色（左侧竖条 + 浅色底块）
#   side  —— 两栏模板左/侧栏（参考文献里的小标题样式）
_SECTION_MACROS = """{% macro section_head(title, style) %}
  {% if style == 'bar' %}<div class="sec-head"><span class="sec-title">{{ title }}</span><span class="sec-line"></span></div>
  {% elif style == 'bg' %}<div class="sec-head bg"><span class="sec-title">{{ title }}</span></div>
  {% elif style == 'light' %}<div class="sec-head light"><span class="sec-title">{{ title }}</span></div>
  {% elif style == 'side' %}<h3 class="side-h">{{ title }}</h3>
  {% else %}<h2>{{ title }}</h2>{% endif %}
{% endmacro %}
{% macro render_section(section, sections, style='h2') %}
  {% if section.key == 'summary' and sections.summary %}
  <section class="block">{{ section_head(section.title, style) }}<p class="summary-text">{{ sections.summary }}</p></section>
  {% elif section.key == 'experience' and sections.experience %}
  <section class="block">{{ section_head(section.title, style) }}
    {% for item in sections.experience %}<article class="item">
      <div class="row"><strong>{{ item.organization }}</strong><span class="meta">{{ item.period }}</span></div>
      {% if item.title %}<div class="role">{{ item.title }}</div>{% endif %}
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>
  {% elif section.key == 'projects' and sections.projects %}
  <section class="block">{{ section_head(section.title, style) }}
    {% for item in sections.projects %}<article class="item">
      <div class="row"><strong>{{ item.name }}</strong><span class="meta">{{ item.period }}</span></div>
      {% if item.tech %}<div class="role">{{ item.tech }}</div>{% endif %}
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>
  {% elif section.key == 'education' and sections.education %}
  <section class="block">{{ section_head(section.title, style) }}
    {% for item in sections.education %}<article class="item">
      <div class="row"><strong>{{ item.school }}</strong><span class="meta">{{ item.period }}</span></div>
      {% if item.degree or item.major %}<div class="role">{{ item.degree }}{% if item.degree and item.major %} · {% endif %}{{ item.major }}</div>{% endif %}
    </article>{% endfor %}
  </section>
  {% elif section.key == 'skills' and sections.skills %}
  <section class="block">{{ section_head(section.title, style) }}
    <div class="skills">{% for skill in sections.skills %}<span class="tag">{{ skill }}</span>{% endfor %}</div>
  </section>
  {% elif section.key == 'honors' and sections.honors %}
  <section class="block">{{ section_head(section.title, style) }}
    {% for item in sections.honors %}<article class="item">
      <div class="row"><strong>{{ item.title }}</strong><span class="meta">{{ item.period }}</span></div>
      {% if item.description %}<div class="role">{{ item.description }}</div>{% endif %}
    </article>{% endfor %}
  </section>
  {% endif %}
{% endmacro %}"""

# 公共版式：所有模板共用同一套度量与结构类，差异只放在各模板的追加 CSS 里。
# 字号用 pt、间距用 mm，与 0018 及 A4 打印基准保持一致；颜色一律“变量优先、参考色兜底”。
_BASE_CSS = """@page { size: A4; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
h1, h2, h3, p { margin: 0; }
h1 { font-size: 21pt; }
h2 { font-size: 12pt; color: var(--accent, #2c3e50); margin: 0 0 2mm; padding-bottom: 1mm; }
h3 { font-size: 11pt; }
.block { margin-top: 4mm; }
article { margin-bottom: 3mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; align-items: baseline; gap: 4mm; }
.row strong { font-weight: 700; min-width: 0; overflow-wrap: anywhere; }
.role { color: #374151; margin: .4mm 0 .8mm; }
.meta { color: #6b7280; font-size: 9.5pt; white-space: nowrap; }
ul { margin: 1mm 0 0 4.5mm; padding: 0; }
li { margin-bottom: .6mm; }
.skills { display: flex; flex-wrap: wrap; gap: 1.8mm 3mm; }
.tag { background: #f3f4f6; border-radius: 1.5mm; padding: .5mm 2mm; }
.summary-text { margin: 0; }
.subtitle { color: #4b5563; font-size: 10pt; }
.contact { color: #4b5563; font-size: 9.5pt; overflow-wrap: anywhere; }
.photo { width: 23mm; height: 29mm; object-fit: cover; border: 1px solid var(--line, #c3ccd6); flex: 0 0 auto; }
.photo.round { width: 25mm; height: 25mm; border-radius: 50%; }
"""

# 分页保护：小标题不能单独留在页尾；条目内部不拆页（参考项目同样只做这两层保护）。
# 用 page-break-after 而不是 break-after：Chromium 打印对前者兼容更稳（沿用 0018）。
_PAGINATION_CSS = """
h2, .sec-head, .side-h { page-break-after: avoid; }
"""

# ---- 1. 经典模板（bizblue）：姓名/照片在左、联系方式双列在右；标题在上、细线在下 ----
BIZBLUE_BODY = """
  <header class="head">
    <div class="head-left">
      {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
      <div class="head-text">
        <h1>{{ basics.name }}</h1>
        {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      </div>
    </div>
    {% if basics.contact %}<div class="head-right">
      {% for part in basics.contact.split(' · ') %}<div class="contact-item">{{ part }}</div>{% endfor %}
    </div>{% endif %}
  </header>
  {% for section in layout.sections %}{{ render_section(section, sections, 'bar') }}{% endfor %}
"""

# 参考项目 bizblue 的视觉：标题蓝色、下方一条整宽细线；头部联系方式两列网格。
# 参考里写死的 #1890FF / #d9e2ef 换成变量兜底，layout 一改即生效。
BIZBLUE_CSS = _BASE_CSS + """
.head { display: flex; justify-content: space-between; align-items: center; gap: 6mm; margin-bottom: 1mm; }
.head-left { display: flex; align-items: center; gap: 4mm; min-width: 0; }
.head-text { min-width: 0; }
.head h1 { font-size: 21pt; letter-spacing: .5pt; color: #111111; margin-bottom: 1mm; }
.head .subtitle { color: #666666; }
.head-right { flex: 0 1 76mm; display: grid; grid-template-columns: 1fr 1fr; gap: 1.2mm 4mm; }
.contact-item { font-size: 9.5pt; color: #333333; overflow-wrap: anywhere; min-width: 0; }
.sec-head { margin: 4mm 0 2mm; }
.sec-title { display: block; font-size: 12pt; font-weight: 700; color: var(--accent, #1890FF); }
.sec-line { display: none; }
.lines .sec-line { display: block; height: 0; border-bottom: var(--line-width, 1px) solid var(--line, #d9e2ef); }
.summary-text { color: #444444; }
"""

# ---- 2. 开放两栏（open）：左蓝右白；左栏放姓名/联系方式/教育/荣誉，右栏放正文 ----
# 左栏教育+荣誉、右栏简介/工作/项目/技能，与参考项目 renderOpen 的分栏一致；
# 每栏内部仍按 layout.sections 的相对顺序遍历，用户排序不会被模板推翻。
OPEN_BODY = """
  <div class="layout">
    <aside class="side">
      {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
      <h1>{{ basics.name }}</h1>
      {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      {% if basics.contact %}{% for part in basics.contact.split(' · ') %}<div class="contact">{{ part }}</div>{% endfor %}{% endif %}
      {% for section in layout.sections %}{% if section.key in ['education', 'honors'] %}{{ render_section(section, sections, 'side') }}{% endif %}{% endfor %}
    </aside>
    <main class="main">
      {% for section in layout.sections %}{% if section.key not in ['education', 'honors'] %}{{ render_section(section, sections, 'bar') }}{% endif %}{% endfor %}
    </main>
  </div>
"""

# 两栏必须不横向溢出：左栏固定 60mm，右栏用 minmax(0,1fr) 让长单词/长邮箱可收缩换行；
# 左侧深色栏用 min-height 撑到接近 A4 内容区（默认页边距 16mm 时 265mm），
# 取值 240mm 是为了兼容 10–24mm 的页边距范围，不写死 297mm 造成空白页（0018 同款取舍）。
OPEN_CSS = _BASE_CSS + """
.layout { display: grid; grid-template-columns: 60mm minmax(0, 1fr); min-height: 240mm; }
.side { background: var(--accent, #1890FF); color: #ffffff; padding: 9mm 6mm; }
.side .photo { display: block; margin: 0 auto 3mm; border: 2px solid #ffffff; }
.side h1 { font-size: 19pt; color: #ffffff; text-align: center; margin-bottom: 1mm; overflow-wrap: anywhere; }
.side .subtitle { color: rgba(255, 255, 255, .92); text-align: center; margin-bottom: 3mm; }
.side .contact { color: rgba(255, 255, 255, .95); font-size: 9pt; margin-bottom: 1mm; }
.side .side-h { color: #ffffff; font-size: 11pt; font-weight: 700; margin: 5mm 0 2mm; padding-bottom: 1mm; border-bottom: 1px solid rgba(255, 255, 255, .45); }
.side strong { color: #ffffff; }
.side .meta { color: rgba(255, 255, 255, .85); white-space: normal; }
.side .role { color: rgba(255, 255, 255, .9); }
.side ul { color: rgba(255, 255, 255, .9); }
.side .block { margin-top: 3mm; }
.main { padding: 9mm 8mm; min-width: 0; }
.main .sec-head { margin: 4mm 0 2mm; }
.main .sec-title { display: block; font-size: 12pt; font-weight: 700; color: var(--accent, #1890FF); }
.main .sec-line { display: none; }
.lines .main .sec-line { display: block; height: 0; border-bottom: var(--line-width, 1px) solid var(--line, #1890FF); }
.main .block { margin-top: 4mm; }
.main .summary-text { color: #444444; }
"""

# ---- 3/4. 标题背景色（titlebg）与标题背景浅色（titlebglight）：共用头部排版 ----
# 参考项目这两套只有“小标题外观”不同，头部完全一致：照片+姓名/求职意向在左，
# 联系方式两列在右；所以头部 CSS 抽公共常量，只在追加 CSS 里换标题样式。
_TITLEBG_BODY_TEMPLATE = """
  <header class="head">
    <div class="head-left">
      {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
      <div class="head-text">
        <h1>{{ basics.name }}</h1>
        {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      </div>
    </div>
    {% if basics.contact %}<div class="head-right">
      {% for part in basics.contact.split(' · ') %}<div class="contact-item">{{ part }}</div>{% endfor %}
    </div>{% endif %}
  </header>
  {% for section in layout.sections %}{{ render_section(section, sections, '__HEAD__') }}{% endfor %}
"""

_TITLEBG_HEAD_CSS = """.head { display: flex; align-items: center; gap: 5mm; flex-wrap: wrap; margin-bottom: 1mm; }
.head-left { display: flex; align-items: center; gap: 4mm; min-width: 0; }
.head-text { min-width: 0; }
.head h1 { font-size: 20pt; color: #111111; margin-bottom: 1mm; }
.head .subtitle { color: #666666; }
.head .photo { width: 18mm; height: 23mm; }
.head .photo.round { width: 20mm; height: 20mm; }
.head-right { flex: 1 1 72mm; display: grid; grid-template-columns: 1fr 1fr; gap: 1mm 4mm; }
.contact-item { font-size: 9pt; color: #333333; overflow-wrap: anywhere; min-width: 0; }
.summary-text { color: #444444; margin-top: 2mm; }
.block { margin-top: 0; }
article { margin-bottom: 2.5mm; }
"""

# 标题背景色：整块实心色块 + 白色标题（参考 .tb-sec-head）。
TITLEBG_CSS = _BASE_CSS + _TITLEBG_HEAD_CSS + """.sec-head.bg { background: var(--accent, #1890FF); border-radius: 1mm; padding: 1.2mm 3mm; margin: 3.5mm 0 2mm; }
.sec-head.bg .sec-title { display: block; font-size: 11.5pt; font-weight: 700; color: #ffffff; }
"""

# 标题背景浅色：左侧 1.2mm 竖条 + 浅色底块 + 深色标题（参考 .tb-light-sec-head）。
# 参考用 color-mix 调浅色，这里改成“白色半透明渐变盖在 layout 色上”：
# 任何 Chromium/Edge 版本都支持，且深浅仍由 --accent 决定，12% 左右的着色接近参考。
TITLEBG_LIGHT_CSS = _BASE_CSS + _TITLEBG_HEAD_CSS + """.sec-head.light { background-color: var(--accent, #1890FF); background-image: linear-gradient(rgba(255, 255, 255, .88), rgba(255, 255, 255, .88)); border-left: 1.2mm solid var(--accent, #1890FF); padding: 1.2mm 3mm; margin: 3.5mm 0 2mm; }
.sec-head.light .sec-title { display: block; font-size: 11.5pt; font-weight: 700; color: #222222; }
"""

# ---- 5/8. 简洁单栏（clean）与优雅知性（elegant）：共用“居中头部 + 单栏”结构 ----
# 两者在参考项目里结构相同（renderClean / renderElegant 都是居中头部 + 顺序模块），
# 差异全在 CSS：clean 是小标题左竖条，elegant 是居中细线与宽字距。
_CENTERED_BODY = """
  <header class="head">
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
    <h1>{{ basics.name }}</h1>
    {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
    {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
  </header>
  {% for section in layout.sections %}{{ render_section(section, sections, 'h2') }}{% endfor %}
"""

# 简洁单栏：标题左竖条是参考项目的固定装饰（不是分隔线），所以不受 show_lines 影响；
# 简介居中收窄到 150mm，长文本不会横跨整页（参考 .tpl-clean .tpl-summary）。
CLEAN_CSS = _BASE_CSS + """
.head { text-align: center; padding-bottom: 2mm; }
.head .photo { display: block; margin: 0 auto 3mm; }
.head h1 { font-size: 23pt; letter-spacing: 2pt; color: #111111; margin-bottom: 1mm; }
.head .subtitle { color: #444444; font-size: 11pt; }
.head .contact { color: #555555; margin-top: 1.5mm; }
h2 { font-size: 12pt; color: var(--accent, #1f3a5f); margin: 4mm 0 2mm; padding: 0 0 0 2mm; border-left: 1.2mm solid var(--accent, #1f3a5f); border-bottom: 0; }
.block { margin-top: 0; }
.summary-text { max-width: 150mm; margin: 0 auto; text-align: center; color: #333333; }
"""

# 优雅知性：居中、宽字距、细线；参考项目里标题色是低饱和棕灰，layout 可覆盖。
ELEGANT_CSS = _BASE_CSS + """
.head { text-align: center; padding-bottom: 2mm; }
.head .photo { display: block; margin: 0 auto 3mm; }
.head h1 { font-size: 24pt; font-weight: 500; letter-spacing: 6pt; color: var(--accent, #8a7f6f); margin-bottom: 2mm; }
.head .subtitle { color: #666666; font-size: 11pt; }
.head .contact { color: #777777; margin-top: 1.5mm; }
h2 { font-size: 12pt; text-align: center; letter-spacing: 2pt; color: var(--accent, #8a7f6f); margin: 4mm 0 2.5mm; padding-bottom: 1.5mm; border-bottom: 0; }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line, #cfc9bd); }
.block { margin-top: 0; }
.summary-text { max-width: 150mm; margin: 0 auto; text-align: center; }
.skills { justify-content: center; }
.tag { background: none; border-bottom: .3mm solid var(--line, #cfc9bd); border-radius: 0; padding: 0 1mm .3mm; }
"""

# ---- 6. 经典两栏（classic）：左侧浅灰信息栏（照片/联系方式/教育）+ 右侧正文 ----
# 教育固定进左栏、其余模块进右栏，与参考 renderClassic 的分栏一致；
# 每栏内部仍按 layout.sections 相对顺序遍历；左侧小标题的底线受 show_lines 控制。
CLASSIC_BODY = """
  <div class="layout">
    <aside class="side">
      {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
      {% if basics.contact %}<h3 class="side-h">联系方式</h3>
      {% for part in basics.contact.split(' · ') %}<div class="contact">{{ part }}</div>{% endfor %}{% endif %}
      {% for section in layout.sections %}{% if section.key == 'education' %}{{ render_section(section, sections, 'side') }}{% endif %}{% endfor %}
    </aside>
    <main class="main">
      <header class="main-head">
        <h1>{{ basics.name }}</h1>
        {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      </header>
      {% for section in layout.sections %}{% if section.key != 'education' %}{{ render_section(section, sections, 'h2') }}{% endif %}{% endfor %}
    </main>
  </div>
"""

CLASSIC_CSS = _BASE_CSS + """
.layout { display: grid; grid-template-columns: 60mm minmax(0, 1fr); min-height: 240mm; }
.side { background: #f2f4f7; padding: 9mm 6mm; }
.side .photo { display: block; margin: 0 auto 3mm; }
.side .side-h { font-size: 11pt; font-weight: 700; color: #111111; margin: 5mm 0 2mm; padding-bottom: 1mm; border-bottom: 0; }
.lines .side .side-h { border-bottom: var(--line-width, 1px) solid var(--line, #cbd2dc); }
.side .contact { font-size: 9pt; color: #333333; margin-bottom: 1mm; }
.side .block { margin-top: 3mm; }
.side strong { color: #111111; }
.side .meta { color: #667085; white-space: normal; }
.side .role { color: #444444; }
.side ul { color: #444444; }
.main { padding: 9mm 8mm; min-width: 0; }
.main h1 { font-size: 19pt; color: #111111; margin-bottom: 1mm; }
.main .subtitle { color: #444444; }
.main h2 { font-size: 12pt; color: var(--accent, #2c3e50); margin: 4mm 0 2mm; border-bottom: 0; }
.lines .main h2 { border-bottom: var(--line-width, 1px) solid var(--line, #cbd2dc); }
.main .block { margin-top: 0; }
"""

# ---- 7. 现代简约（modern）：整块色条头部 + 时间线正文 ----
# 参考项目头部是实心色块（底色取 layout.title_color），标题下细线；正文条目加
# 左侧时间线与圆点（参考 .tpl-modern 的容器级 pad/边框思路，圆点是本项目原有视觉）。
MODERN_BODY = """
  <header class="head">
    <div class="head-text">
      <h1>{{ basics.name }}</h1>
      {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
    </div>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
  </header>
  <div class="body">{% for section in layout.sections %}{{ render_section(section, sections, 'h2') }}{% endfor %}</div>
"""

MODERN_CSS = _BASE_CSS + """
.head { background: var(--accent, #2563eb); color: #ffffff; display: flex; justify-content: space-between; align-items: center; gap: 6mm; padding: 6mm 7mm; }
.head .photo { border: 2px solid #ffffff; }
.head h1 { font-size: 23pt; color: #ffffff; letter-spacing: 1pt; margin-bottom: 1mm; }
.head .subtitle { color: rgba(255, 255, 255, .92); }
.head .contact { color: rgba(255, 255, 255, .9); margin-top: 1.5mm; max-width: 108mm; }
.body { padding-top: 1mm; }
h2 { font-size: 12pt; color: var(--accent, #2563eb); margin: 4mm 0 2.5mm; padding-bottom: 1.2mm; border-bottom: 0; }
.lines h2 { border-bottom: var(--line-width, 1px) solid var(--line, #c3ccd6); }
.item { position: relative; padding-left: 4.5mm; border-left: 1px solid var(--line, #c3ccd6); }
.item::before { content: ""; position: absolute; left: -1.1mm; top: 1.5mm; width: 2mm; height: 2mm; border-radius: 50%; background: var(--accent, #2563eb); }
.block { margin-top: 0; }
.summary-text { color: #333333; }
.tag { background: rgba(0, 0, 0, .05); color: var(--accent, #2563eb); border-radius: 4mm; padding: .6mm 2.6mm; }
"""

# ---- 9. 紧凑实用（compact）：密排 + 标签化技能 ----
# 参考紧凑套的头部只有一行姓名/意向/联系方式；本项目要求每套都支持照片，
# 所以把照片放在头部右侧（参考里没有照片，这是唯一的结构性差异）。
# 正文行距/条目间距收紧，标题用左侧粗竖条 + 小字号，技能做成描边标签。
_PLAIN_BODY = """
  <header class="head">
    <div class="head-text">
      <h1>{{ basics.name }}</h1>
      {% if basics.title %}<div class="subtitle">{{ basics.title }}</div>{% endif %}
      {% if basics.contact %}<div class="contact">{{ basics.contact }}</div>{% endif %}
    </div>
    {% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}
  </header>
  {% for section in layout.sections %}{{ render_section(section, sections, 'h2') }}{% endfor %}
"""

COMPACT_CSS = _BASE_CSS + """
body { font-size: 10pt; line-height: 1.42; color: #1f2937; }
.head { display: flex; justify-content: space-between; align-items: center; gap: 5mm; flex-wrap: wrap; padding-bottom: 1.5mm; margin-bottom: 1mm; }
.head-text { flex: 1 1 100mm; min-width: 0; }
.head .photo { width: 19mm; height: 25mm; }
.head .photo.round { width: 21mm; height: 21mm; }
.head h1 { font-size: 17pt; color: #111111; margin-bottom: .5mm; }
.head .subtitle { color: #444444; font-size: 9.5pt; }
.head .contact { color: #555555; font-size: 8.5pt; }
.lines .head { border-bottom: var(--line-width, 1px) solid var(--line, #b9c2cc); }
h2 { font-size: 10.5pt; color: var(--accent, #5b6b7b); margin: 2.5mm 0 1.2mm; padding: 0 0 0 2mm; border-left: 1mm solid var(--accent, #5b6b7b); border-bottom: 0; }
.block { margin-top: 0; }
article { margin-bottom: 2mm; }
.role { margin: .2mm 0 .4mm; font-size: 9.5pt; }
.meta { font-size: 9pt; }
ul { margin-left: 4mm; }
li { margin-bottom: .3mm; }
.tag { background: #eef1f4; color: var(--accent, #5b6b7b); border: 1px solid var(--line, #b9c2cc); border-radius: 1mm; padding: .2mm 1.6mm; font-size: 8.5pt; }
.summary-text { color: #333333; }
"""


def _page(body: str) -> str:
    """拼模板骨架：head 注入模板 CSS，body 带 layout CSS 变量与分隔线开关类。

    分隔线统一由 body 的 lines 类控制：单栏/双栏只写一份 CSS 分支，模板里不用
    每个小标题都判断 show_lines；投影层已把 line_width=0 折叠成 show_lines=False。
    """
    return (
        '<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
        "<style>{{ css | safe }}</style></head>\n"
        + _SECTION_MACROS
        + '<body class="{% if layout.show_lines %}lines{% endif %}" '
        'style="--accent:{{ layout.title_color }};--line:{{ layout.line_color }};'
        '--line-width:{{ layout.line_width }}px">\n'
        + body
        + "\n</body></html>"
    )


# 9 套模板的清单：名称/描述与参考项目 TEMPLATES 对齐，layout 用稳定英文值
# （与旧模板的 single_column/two_column 等并存，前端按 layout 找缩略图也不会误判）。
_TEMPLATE_SPECS = [
    {
        "template_id": BIZBLUE_TEMPLATE_ID,
        "version_id": BIZBLUE_VERSION_ID,
        "name": "经典模板",
        "layout": "bizblue",
        "description": "经典商务单栏：蓝色小标题 + 细线分隔，姓名与联系方式并排",
        "body": BIZBLUE_BODY,
        "css": BIZBLUE_CSS,
    },
    {
        "template_id": OPEN_TEMPLATE_ID,
        "version_id": OPEN_VERSION_ID,
        "name": "开放两栏",
        "layout": "open",
        "description": "左蓝右白双栏：姓名/联系方式/教育/荣誉在左，正文在右",
        "body": OPEN_BODY,
        "css": OPEN_CSS,
    },
    {
        "template_id": TITLEBG_TEMPLATE_ID,
        "version_id": TITLEBG_VERSION_ID,
        "name": "标题背景色",
        "layout": "titlebg",
        "description": "小标题带实心色块，头部照片 + 双列联系方式",
        "body": _TITLEBG_BODY_TEMPLATE.replace("__HEAD__", "bg"),
        "css": TITLEBG_CSS,
    },
    {
        "template_id": TITLEBG_LIGHT_TEMPLATE_ID,
        "version_id": TITLEBG_LIGHT_VERSION_ID,
        "name": "标题背景浅色",
        "layout": "titlebglight",
        "description": "标题左侧竖条 + 浅色底块 + 深色字，克制易读",
        "body": _TITLEBG_BODY_TEMPLATE.replace("__HEAD__", "light"),
        "css": TITLEBG_LIGHT_CSS,
    },
    {
        "template_id": CLEAN_TEMPLATE_ID,
        "version_id": CLEAN_VERSION_ID,
        "name": "简洁单栏",
        "layout": "clean",
        "description": "通栏居中的头部，信息层次清晰，适合大多数岗位",
        "body": _CENTERED_BODY,
        "css": CLEAN_CSS,
    },
    {
        "template_id": CLASSIC_TEMPLATE_ID,
        "version_id": CLASSIC_VERSION_ID,
        "name": "经典两栏",
        "layout": "classic",
        "description": "左侧浅灰信息栏 + 右侧正文，稳重经典",
        "body": CLASSIC_BODY,
        "css": CLASSIC_CSS,
    },
    {
        "template_id": MODERN_TEMPLATE_ID,
        "version_id": MODERN_VERSION_ID,
        "name": "现代简约",
        "layout": "modern",
        "description": "色块头部 + 时间线正文，适合技术与设计岗位",
        "body": MODERN_BODY,
        "css": MODERN_CSS,
    },
    {
        "template_id": ELEGANT_TEMPLATE_ID,
        "version_id": ELEGANT_VERSION_ID,
        "name": "优雅知性",
        "layout": "elegant",
        "description": "居中排版、细线分隔与宽字距，气质沉稳",
        "body": _CENTERED_BODY,
        "css": ELEGANT_CSS,
    },
    {
        "template_id": COMPACT_TEMPLATE_ID,
        "version_id": COMPACT_VERSION_ID,
        "name": "紧凑实用",
        "layout": "compact",
        "description": "密排与标签化技能，适合一页内容较多",
        "body": _PLAIN_BODY,
        "css": COMPACT_CSS,
    },
]


def _templates_table():
    """迁移里只用到列定义，不依赖 ORM 模型（历史迁移不能跟着模型改）。"""
    return sa.table(
        "templates",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )


def _versions_table():
    """template_versions 的全部写入列：html 存 Jinja 骨架，css 存模板样式。"""
    return sa.table(
        "template_versions",
        sa.column("id", sa.String),
        sa.column("template_id", sa.String),
        sa.column("number", sa.Integer),
        sa.column("layout", sa.String),
        sa.column("html", sa.Text),
        sa.column("css", sa.Text),
        sa.column("published", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )


def _version_rows() -> list[dict]:
    """9 条已发布版本（每套模板 v1）：html 由 body 拼骨架，css 追加分页保护。"""
    created = datetime(2026, 11, 3, tzinfo=timezone.utc)
    return [
        {
            "id": spec["version_id"],
            "template_id": spec["template_id"],
            "number": 1,
            "layout": spec["layout"],
            "html": _page(spec["body"]),
            "css": spec["css"] + _PAGINATION_CSS,
            "published": True,
            "created_at": created,
        }
        for spec in _TEMPLATE_SPECS
    ]


def upgrade():
    """插入 9 套模板 + 9 条已发布版本，并把旧 6 套模板的版本设为未发布。

    先插 templates 再插 template_versions（template_id 外键）；旧版本的 published
    只改标记、不动 html/css，历史 documents 的模板引用仍能解析到原内容。
    """
    created = datetime(2026, 11, 3, tzinfo=timezone.utc)
    op.bulk_insert(
        _templates_table(),
        [
            {
                "id": spec["template_id"],
                "name": spec["name"],
                "description": spec["description"],
                "created_at": created,
            }
            for spec in _TEMPLATE_SPECS
        ],
    )
    op.bulk_insert(_versions_table(), _version_rows())

    versions = _versions_table()
    op.execute(
        versions.update()
        .where(versions.c.template_id.in_(OLD_TEMPLATE_IDS))
        .values(published=False)
    )


def downgrade():
    """删除本迁移插入的 9 套模板/版本，并恢复旧版本的发布标记。

    先删版本再删模板满足外键顺序；若 documents 已引用新版本，删除会因外键失败——
    回滚不应破坏历史 PDF 的模板引用，这是有意的保护（与 0018 一致）。
    旧版本恢复 True 对应 upgrade 前的状态：旧 6 套模板的 9 个版本原本全部已发布。
    """
    versions = _versions_table()
    templates = _templates_table()
    version_ids = [spec["version_id"] for spec in _TEMPLATE_SPECS]
    template_ids = [spec["template_id"] for spec in _TEMPLATE_SPECS]
    op.execute(versions.delete().where(versions.c.id.in_(version_ids)))
    op.execute(templates.delete().where(templates.c.id.in_(template_ids)))

    old_versions = _versions_table()
    op.execute(
        old_versions.update()
        .where(old_versions.c.template_id.in_(OLD_TEMPLATE_IDS))
        .values(published=True)
    )
