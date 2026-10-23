"""Step 5 文档渲染：模板、模板版本、PDF 文档记录。

为什么三张表一起建：模板（名称）→ 模板版本（HTML/CSS/布局，发布后只读）→
文档（引用 confirmed 简历版本 + 模板版本 + 生成文件）是同一条渲染链，缺一张
都无法保证“历史 PDF 可复现”。documents 只存引用，不复制简历正文。

为什么在迁移里 seed 两套内置模板：MVP 固定“经典单栏/现代双栏”两套，
用户不能编辑模板；固定 UUID 让测试和前端可以稳定引用，不依赖运行期随机 ID。
模板版本发布后不可原地修改（docs/02 §4.17 不变量），后续改样式应新增版本。
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"

# 固定 UUID：模板/版本各两个，测试与前端可直接引用，避免 seed 顺序影响。
CLASSIC_TEMPLATE_ID = "00000000-0000-4000-8000-000000000001"
MODERN_TEMPLATE_ID = "00000000-0000-4000-8000-000000000002"
CLASSIC_VERSION_ID = "00000000-0000-4000-8000-000000000011"
MODERN_VERSION_ID = "00000000-0000-4000-8000-000000000012"

# 两套模板共用同一份投影（backend/app/services/documents.py:project_resume）；
# 模板只决定排版，不自行推断字段，避免“模板里藏业务规则”。
BASE_CSS = """
@page { size: A4; margin: 16mm 15mm; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 10.5pt; line-height: 1.55; color: #1f2937; }
h1 { font-size: 21pt; margin: 0 0 2mm; letter-spacing: .5pt; }
h2 { font-size: 12pt; margin: 5mm 0 2mm; padding-bottom: 1mm; border-bottom: 1.5px solid #d1d5db; }
.subtitle { color: #4b5563; font-size: 10pt; margin-bottom: 3mm; }
article { margin-bottom: 3.5mm; break-inside: avoid; }
.row { display: flex; justify-content: space-between; gap: 4mm; }
.role { color: #374151; margin: .5mm 0 1mm; }
ul { margin: 1mm 0 0 5mm; padding: 0; }
li { margin-bottom: .8mm; }
.skills { display: flex; flex-wrap: wrap; gap: 2mm 4mm; }
.tag { background: #f3f4f6; border-radius: 2mm; padding: .6mm 2mm; }
"""

SINGLE_COLUMN_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{{ css | safe }}</style></head>
<body>
  <header>
    <h1>{{ basics.name }}</h1>
    <div class="subtitle">{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}</div>
  </header>
  {% if sections.summary %}<section><h2>个人简介</h2><p>{{ sections.summary }}</p></section>{% endif %}
  {% if sections.experience %}<section><h2>工作经历</h2>
    {% for item in sections.experience %}<article>
      <div class="row"><strong>{{ item.organization }}</strong><span>{{ item.period }}</span></div>
      <div class="role">{{ item.title }}</div>
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>{% endif %}
  {% if sections.projects %}<section><h2>项目经历</h2>
    {% for item in sections.projects %}<article>
      <div class="row"><strong>{{ item.name }}</strong><span>{{ item.period }}</span></div>
      {% if item.tech %}<div class="role">{{ item.tech }}</div>{% endif %}
      {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
    </article>{% endfor %}
  </section>{% endif %}
  {% if sections.education %}<section><h2>教育经历</h2>
    {% for item in sections.education %}<article>
      <div class="row"><strong>{{ item.school }}</strong><span>{{ item.period }}</span></div>
      <div class="role">{{ item.degree }}{% if item.major %} · {{ item.major }}{% endif %}</div>
    </article>{% endfor %}
  </section>{% endif %}
  {% if sections.skills %}<section><h2>技能</h2><div class="skills">{% for skill in sections.skills %}<span class="tag">{{ skill }}</span>{% endfor %}</div></section>{% endif %}
</body></html>"""

TWO_COLUMN_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>{{ css | safe }}</style>
<style>
  .layout { display: grid; grid-template-columns: 62mm 1fr; gap: 7mm; }
  .side h2 { margin-top: 4mm; }
  .side { color: #374151; }
  .side .item { margin-bottom: 2.5mm; }
</style></head>
<body>
  <header>
    <h1>{{ basics.name }}</h1>
    <div class="subtitle">{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}</div>
  </header>
  <div class="layout">
    <aside class="side">
      {% if sections.skills %}<section><h2>技能</h2>{% for skill in sections.skills %}<div class="item">{{ skill }}</div>{% endfor %}</section>{% endif %}
      {% if sections.education %}<section><h2>教育</h2>{% for item in sections.education %}<div class="item"><strong>{{ item.school }}</strong><div>{{ item.degree }}{% if item.major %} · {{ item.major }}{% endif %}</div><div>{{ item.period }}</div></div>{% endfor %}</section>{% endif %}
    </aside>
    <main>
      {% if sections.summary %}<section><h2>个人简介</h2><p>{{ sections.summary }}</p></section>{% endif %}
      {% if sections.experience %}<section><h2>工作经历</h2>
        {% for item in sections.experience %}<article>
          <div class="row"><strong>{{ item.organization }}</strong><span>{{ item.period }}</span></div>
          <div class="role">{{ item.title }}</div>
          {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
        </article>{% endfor %}
      </section>{% endif %}
      {% if sections.projects %}<section><h2>项目经历</h2>
        {% for item in sections.projects %}<article>
          <div class="row"><strong>{{ item.name }}</strong><span>{{ item.period }}</span></div>
          {% if item.tech %}<div class="role">{{ item.tech }}</div>{% endif %}
          {% if item.bullets %}<ul>{% for bullet in item.bullets %}<li>{{ bullet }}</li>{% endfor %}</ul>{% endif %}
        </article>{% endfor %}
      </section>{% endif %}
    </main>
  </div>
</body></html>"""


def upgrade():
    op.create_table(
        "templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "template_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("template_id", sa.String(36), sa.ForeignKey("templates.id"), nullable=False, index=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("layout", sa.String(20), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("css", sa.Text(), nullable=False),
        sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("template_id", "number", name="uq_template_versions_template_number"),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=False, index=True),
        sa.Column("resume_version_id", sa.String(36), sa.ForeignKey("resume_versions.id"), nullable=False, index=True),
        sa.Column("template_version_id", sa.String(36), sa.ForeignKey("template_versions.id"), nullable=False),
        sa.Column("file_id", sa.String(36), sa.ForeignKey("files.id"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("options", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
    )

    # seed 两套内置模板；published=1 才可被选择（docs/02 §11.1）。
    created = datetime(2026, 10, 23, tzinfo=timezone.utc)
    op.bulk_insert(
        sa.table("templates", sa.column("id", sa.String), sa.column("name", sa.String), sa.column("description", sa.Text), sa.column("created_at", sa.DateTime(timezone=True))),
        [
            {"id": CLASSIC_TEMPLATE_ID, "name": "经典单栏", "description": "单栏、稳重，适合通用岗位", "created_at": created},
            {"id": MODERN_TEMPLATE_ID, "name": "现代双栏", "description": "左侧技能/教育，右侧经历，信息密度高", "created_at": created},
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
            {"id": CLASSIC_VERSION_ID, "template_id": CLASSIC_TEMPLATE_ID, "number": 1, "layout": "single_column", "html": SINGLE_COLUMN_HTML, "css": BASE_CSS, "published": True, "created_at": created},
            {"id": MODERN_VERSION_ID, "template_id": MODERN_TEMPLATE_ID, "number": 1, "layout": "two_column", "html": TWO_COLUMN_HTML, "css": BASE_CSS, "published": True, "created_at": created},
        ],
    )


def downgrade():
    op.drop_table("documents")
    op.drop_table("template_versions")
    op.drop_table("templates")
