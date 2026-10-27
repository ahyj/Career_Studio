"""V1.1 第三套 PDF 模板（FUT-09 可选）：技术紧凑版。

为什么新增迁移而不是改 0007：0007 已应用，模板版本发布后不可原地修改
（docs/02 §4.17 不变量）；第三套模板作为独立种子插入，旧库升级即可获得，
不触碰“经典单栏/现代双栏”两套现有模板的 HTML/CSS。

为什么用固定 UUID：与 0007 一致，测试和前端可稳定引用；created_at 取一个
晚于前两套的固定时间，保证 /api/templates 的排序仍把新模板排在最后，
现有“取第一套模板”的调用方（预览默认模板）行为不变。

为什么 layout 用新值 compact：布局是模板版本的对外标识，新值让前端/测试
能区分“技术紧凑版”，同时不改变已有 single_column/two_column 的语义。
模板只负责排版，数据仍来自 project_resume 的 basics/sections，不新增业务规则。
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"

# 固定 UUID：模板与版本各一个，延续 0007 的编号习惯（模板 0001/0002 → 0003）。
COMPACT_TEMPLATE_ID = "00000000-0000-4000-8000-000000000003"
COMPACT_VERSION_ID = "00000000-0000-4000-8000-000000000013"

# 技术岗紧凑单栏：A4、窄页边距、左侧细色条强调标题，技能用标签，经历/项目
# 分块且块内避免跨页。只用系统字体（微软雅黑/宋体），无外部字体、无网络、无 JS。
COMPACT_CSS = """
@page { size: A4; margin: 14mm 13mm; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10pt; line-height: 1.45; color: #1f2937; }
header { border-left: 3.5mm solid #0f766e; padding-left: 4mm; margin-bottom: 3mm; }
h1 { font-size: 19pt; margin: 0 0 1.2mm; letter-spacing: .4pt; }
.subtitle { color: #4b5563; font-size: 9.5pt; }
h2 { font-size: 10.5pt; margin: 4mm 0 1.6mm; padding-left: 2.5mm; border-left: 1.2mm solid #0f766e; color: #0f766e; letter-spacing: .5pt; }
p { margin: 0; }
article { margin-bottom: 2.6mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .3mm 0 .8mm; font-size: 9.5pt; }
ul { margin: .8mm 0 0 4.5mm; padding: 0; }
li { margin-bottom: .5mm; }
.skills { display: flex; flex-wrap: wrap; gap: 1.6mm 2.2mm; }
.tag { background: #eef2f1; color: #0f766e; border: .2mm solid #cfe0dd; border-radius: 1mm; padding: .3mm 1.6mm; font-size: 9pt; }
.meta { color: #6b7280; font-size: 9pt; white-space: nowrap; }
"""

COMPACT_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{{ css | safe }}</style></head>
<body>
  <header>
    <h1>{{ basics.name }}</h1>
    <div class="subtitle">{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}</div>
  </header>
  {% if sections.summary %}<section><h2>个人简介</h2><p>{{ sections.summary }}</p></section>{% endif %}
  {% if sections.skills %}<section><h2>技能</h2><div class="skills">{% for skill in sections.skills %}<span class="tag">{{ skill }}</span>{% endfor %}</div></section>{% endif %}
  {% if sections.experience %}<section><h2>工作经历</h2>
    {% for item in sections.experience %}<article>
      <div class="row"><strong>{{ item.organization }}</strong><span class="meta">{{ item.period }}</span></div>
      <div class="role">{{ item.title }}</div>
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>{% endif %}
  {% if sections.projects %}<section><h2>项目经历</h2>
    {% for item in sections.projects %}<article>
      <div class="row"><strong>{{ item.name }}</strong><span class="meta">{{ item.period }}</span></div>
      {% if item.tech %}<div class="role">{{ item.tech }}</div>{% endif %}
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>{% endif %}
  {% if sections.education %}<section><h2>教育经历</h2>
    {% for item in sections.education %}<article>
      <div class="row"><strong>{{ item.school }}</strong><span class="meta">{{ item.period }}</span></div>
      <div class="role">{{ item.degree }}{% if item.major %} · {{ item.major }}{% endif %}</div>
    </article>{% endfor %}
  </section>{% endif %}
</body></html>"""


def upgrade():
    """插入“技术紧凑版”模板与已发布版本；旧库升级后 /api/templates 多出第三套。"""
    created = datetime(2026, 10, 27, tzinfo=timezone.utc)
    op.bulk_insert(
        sa.table(
            "templates",
            sa.column("id", sa.String),
            sa.column("name", sa.String),
            sa.column("description", sa.Text),
            sa.column("created_at", sa.DateTime(timezone=True)),
        ),
        [
            {
                "id": COMPACT_TEMPLATE_ID,
                "name": "技术紧凑版",
                "description": "单栏紧凑、左侧色条强调，技能标签化，适合技术岗",
                "created_at": created,
            }
        ],
    )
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
        [
            {
                "id": COMPACT_VERSION_ID,
                "template_id": COMPACT_TEMPLATE_ID,
                "number": 1,
                "layout": "compact",
                "html": COMPACT_HTML,
                "css": COMPACT_CSS,
                "published": True,
                "created_at": created,
            }
        ],
    )


def downgrade():
    """删除第三套模板种子，回到 0013 的两套模板状态。

    先删版本再删模板，满足外键顺序。若已有 documents 引用该版本，删除会因
    外键约束失败——这是有意的保护：回滚不应悄悄破坏已生成 PDF 的历史引用，
    需要真正回滚时先人工确认这些文档已不再需要。
    """
    versions = sa.table("template_versions", sa.column("id", sa.String))
    templates = sa.table("templates", sa.column("id", sa.String))
    op.execute(versions.delete().where(versions.c.id == COMPACT_VERSION_ID))
    op.execute(templates.delete().where(templates.c.id == COMPACT_TEMPLATE_ID))
