# 2026-11-01 简历能力增强契约（S0）

> 状态：本批实现的唯一契约来源；backend / frontend-editor / frontend-studio / docs 四个施工方都以此为准。
> 授权：用户 2026-11-01 明确选择「B. 完整：功能模块 + 预览 + 模板 6 套 + 照片 + 模块排序/标题配色 + DOCX 导出」。
> 参考实现：`D:\resume-builder\resume-builder`（纯静态简历工坊，只借鉴版式与交互思路，不复制其代码结构）。
> 与路线图的差异：`docs/05` 只规划到 3 套模板（FUT-09），模板定制属 V2（FUT-18）；本次提前实现已获用户确认，docs 需同步标注「按用户指令提前实现」。

---

## 0. 总原则

1. 旧数据、旧模板版本、旧文档历史**不修改**：所有新增能力通过「新增条目类型 / 新增模板版本 / 新增迁移」落地。
2. 预览、PDF、DOCX 三者必须消费**同一份投影** `project_resume`，否则版式会漂移（`docs/02` §11.2）。
3. 后端仍是事实边界：`confirmed` 版本不可变；PDF/DOCX 只接受 confirmed；HTML 预览可以看 draft，但不改变草稿状态。
4. 不新增第三方依赖：`python-docx` 已在 `backend/pyproject.toml`；前端不新增包。
5. 模板与前端都不允许外部字体、网络请求、`<script>`、JS；照片用 data URL 内联。

---

## 1. 数据契约：`ResumeItem.item_type`

| item_type | data 字段 | 说明 |
| --- | --- | --- |
| `basics` | `name`、`title`、`city`、`email`、`phone`、`summary`、`photo`、`photo_shape` | 原有字段不变；`photo`/`photo_shape` 为新增可选字段 |
| `summary` | `text` | 自我评价，保持不变（也接受 `content`） |
| `experience` | `title`、`organization`、`period`、`bullets[]` | 保持现有解析（也接受 `role`/`company`/`date`） |
| `project` | `name`、`period`、`tech`、`bullets[]` | `tech` 支持 list 或「、/，/,/;」分隔字符串（现有 `_split_tags`） |
| `education` | `school`、`degree`、`major`、`period` | 保持现有字段 |
| `skill` / `skills` | `skills[]` 或 `text` | 保持现有解析 |
| `honor` | `title`、`description`、`period` | **新增**：荣誉证书；渲染为一行标题 + 可选说明 |
| `layout` | 见 §1.1 | **新增**：版式设置（模块顺序、小标题、配色、分隔线） |

### 1.1 `layout` 条目（新增）

```json
{
  "section_order": ["summary", "experience", "projects", "education", "skills", "honors"],
  "section_titles": { "summary": "个人简介", "experience": "工作经历" },
  "title_color": "#2c3e50",
  "line_color": "#c3ccd6",
  "line_width": 1,
  "show_lines": true
}
```

规则（服务端必须做兜底，不能信任前端）：

- `section_order` 只允许 6 个 key：`summary`、`experience`、`projects`、`education`、`skills`、`honors`；重复、未知、非字符串项忽略；未出现的 key 按默认顺序补到末尾。
- 默认顺序：`["summary", "experience", "projects", "education", "skills", "honors"]`。
- 默认小标题：`summary=个人简介`、`experience=工作经历`、`projects=项目经历`、`education=教育经历`、`skills=专业技能`、`honors=荣誉证书`。
- `title_color` / `line_color`：必须匹配 `^#[0-9a-fA-F]{6}$`，否则回落默认（`#2c3e50` / `#c3ccd6`）。
- `line_width`：整数 0–3，默认 1；`show_lines=false` 表示不显示分隔线（与 `line_width=0` 等价）。
- 最多只认第一条 `layout` 条目；后续同类型条目忽略。
- 版式设置属于「版式」而不是「事实」，不参与确认版本的事实校验，但不能因此放宽条目可见性/确认逻辑。

### 1.2 照片（`basics.photo` / `basics.photo_shape`）

- `photo` 只接受 `data:image/(jpeg|png|webp);base64,` 前缀的字符串，总长度 ≤ `800_000` 字符；不满足则**丢弃照片**（不报错，不阻断渲染）。
- `photo_shape` 只接受 `rect` / `round`，默认 `rect`。
- 前端在上传时用 canvas 压缩：最长边 ≤ 420px、JPEG quality 0.85，仍超限则提示用户换小图。
- 照片是 data URL，不写入文件表、不新增接口；`render.py` 的 HTML 体积上限 2MB 继续生效。

---

## 2. 投影契约：`project_resume(version, allow_draft=False)`

输出（在现有结构上扩展）：

```json
{
  "basics": {
    "name": "张明", "title": "后端工程师",
    "contact": "上海 · z@example.com",
    "summary": "……",
    "photo": "data:image/jpeg;base64,... | ''",
    "photo_shape": "rect"
  },
  "sections": {
    "summary": "……",
    "experience": [{"title": "", "organization": "", "period": "", "bullets": []}],
    "projects": [{"name": "", "period": "", "tech": "", "bullets": []}],
    "education": [{"school": "", "degree": "", "major": "", "period": ""}],
    "skills": ["Python", "FastAPI"],
    "honors": [{"title": "", "description": "", "period": ""}]
  },
  "layout": {
    "sections": [{"key": "summary", "title": "个人简介"}],
    "title_color": "#2c3e50",
    "line_color": "#c3ccd6",
    "line_width": 1,
    "show_lines": true
  },
  "meta": {"version_id": "…", "revision": 1, "title": "…"}
}
```

- `layout.sections` 已完成排序与标题合并，模板只遍历它，不再自己决定顺序。
- `allow_draft=True` 只给 HTML 预览用；`allow_draft=False`（默认）保持现有「draft 直接拒绝」行为，PDF/DOCX 不得传 True。
- 未知 `item_type` 仍不进模板（宁可少渲染，不塞未知 JSON）。

---

## 3. 模板契约

### 3.1 模板清单（`/api/templates` 返回 6 条，按此顺序）

| 顺序 | 模板 | layout | 版本 |
| --- | --- | --- | --- |
| 1 | 经典单栏 | `single_column` | v2（新增） |
| 2 | 现代双栏 | `two_column` | v2（新增） |
| 3 | 技术紧凑版 | `compact` | v2（新增） |
| 4 | 现代简约 | `modern` | v1 |
| 5 | 优雅知性 | `elegant` | v1 |
| 6 | 开放两栏 | `open` | v1 |

- **旧 v1 版本内容不修改、不删除**；每个模板新增一个 v2（或新模板 v1）版本，`published=true`，并使用 `layout` 变量。
- `list_published_templates` 改为「每个模板只返回最新发布版本」，所以接口仍返回 6 条；旧版本保留给历史文档复现。
- 迁移文件：`backend/alembic/versions/0018_*.py`，必须可 upgrade/downgrade 往返。
- 新增模板的版式借鉴参考项目：现代简约（色块头部 + 时间线）、优雅知性（居中排版 + 细线）、开放两栏（左栏信息 + 右栏正文）。

### 3.2 模板 HTML 规则

- 只用系统字体（微软雅黑 / 宋体），无 `@import`、无 `url()`、无 `<script>`、无表单。
- 渲染根节点带 CSS 变量，供模块排序/配色生效：

```html
<body style="--accent:{{ layout.title_color }};--line:{{ layout.line_color }};--line-width:{{ layout.line_width }}px">
```

- 遍历 `layout.sections`，用 `{% if section.key == 'experience' %}` 分支渲染各模块；`section.title` 作小标题。
- 照片：`{% if basics.photo %}<img class="photo {{ basics.photo_shape }}" src="{{ basics.photo }}" alt="">{% endif %}`。
- 分页：`article{break-inside:avoid}`；A4 页边距由 `render._render_options` 控制，模板内不写死 `@page` 的 margin（使用 `@page{size:A4}` 即可）。
- `show_lines=false` / `line_width=0` 时不渲染分隔线（用 `{% if layout.show_lines %}` 控制）。

### 3.3 渲染

- `render_html(version, template_version, options, allow_draft=False)`：透传 layout，仅 HTML 预览允许 draft。
- `_render_options` 增加 `margin_mm` 已在实现中；本次只需确认 UI 能传。

---

## 4. API 契约

| 端点 | 变化 | 说明 |
| --- | --- | --- |
| `GET /api/templates` | 返回 6 条 | 字段不变（`template_id`/`name`/`description`/`version_id`/`number`/`layout`） |
| `GET /api/resume-versions/{vid}/preview` | **重写** | 返回模板 HTML（`text/html`），支持 draft；query：`template_version_id`（可选，缺省第一条已发布模板）、`font_size`、`font_family`、`line_height`、`margin_mm`；404/400 语义沿用 `active_resume_version` |
| `GET /api/resume-versions/{vid}/preview.pdf` | 不变 | 仍只接受 confirmed；options 增加 `margin_mm` 已支持 |
| `POST /api/resume-versions/{vid}/documents` | options 增加 `margin_mm` | 前端文档工作室传页边距 |
| `GET /api/resume-versions/{vid}/docx?template_version_id=` | **新增** | 只接受 confirmed + owner；返回 `attachment` DOCX；文件名 `resume-{version.title}.docx`（中文按 RFC 5987 编码，不写日志正文） |

DOCX 内容（通用单栏，按 `layout.section_order` 排序；不做 6 套版式复刻，这是明确限制）：

- 姓名（大号）、求职意向、联系方式、照片（若存在）。
- 各模块按顺序：小标题（用 `layout.title_color`）、条目字段、bullet 列表。
- 中文字体：`微软雅黑`；A4 页边距 16mm；页脚可省略。
- 失败语义：非 confirmed → 400 `confirmed_version_required`；模板不存在 → 400 `template_not_found`；无权 → 404（沿用现有 owner 校验）。

---

## 5. 前端契约

### 5.1 `/resumes`（frontend-editor）

- 布局：宽屏左右两栏（左编辑、右 A4 预览）；≤1024px 上下堆叠，≤390px 单列；预览容器按 A4 比例（210:297）。
- 编辑器分区（按 `layout.section_order` 顺序展示）：基础信息（含照片上传/形状）、教育经历、工作经历、项目经历、专业技能、荣誉证书、自我评价。
- 条目操作：新增 / 删除 / 上移 / 下移 / 显示隐藏；条目字段用结构化表单（`el-input` / `el-select` / `el-button` / `el-switch` / `el-tag` 等，**按需 import**，项目未全局注册 Element Plus）。
- 版式面板：模块顺序（上移/下移）、小标题输入、标题色/分隔线色（`el-color-picker`）、分隔线粗细（`el-select`）、显示分隔线（`el-switch`）。
- 保存：沿用 `revision` 乐观锁 + 900ms 防抖 + 409/400 处理；`layout` 与 `honor` 条目必须随 `items` 一起提交（`buildSaveItems` 扩展）。
- 预览：`iframe` 指向 `/api/resume-versions/{vid}/preview?template_version_id=…&font_size=…&margin_mm=…&t=…`；保存成功后刷新；draft 也预览，并提示「草稿预览，确认后导出」。
- 五态：loading / empty / error / success / disabled（confirmed 只读）。
- 确认版本：保留「我已核对条目中的事实」勾选，不允许自动确认。

### 5.2 `/documents`（frontend-studio）

- 模板卡片 6 个（名称 + 描述 + 版式缩略图），点击即时刷新预览。
- 版式控件：正文字号、字体、行高、**页边距 10–24mm（默认 16）**；任一变化 400ms 防抖刷新 PDF 预览。
- 生成 PDF 时 options 传 `margin_mm`；生成后历史列表不变。
- 新增「导出 Word」按钮：调用 `/docx` 端点，浏览器下载。
- 五态与现有 E2E 文案保持兼容（「模板」「生成 PDF」「历史」等既有文案不要改）。

### 5.3 通用

- 每页五态、label/focus/键盘可用；颜色不作为唯一信息载体。
- 组件注释用中文，写「为什么」，不写「设置标题」这类复述。

---

## 6. 文件所有权（写入范围，禁止越界）

| 施工方 | 允许修改 |
| --- | --- |
| backend | `backend/app/services/documents.py`、`backend/app/services/render.py`、`backend/app/services/resume_docx.py`（新增）、`backend/app/api/routes.py`、`backend/alembic/versions/0018_*.py`（新增）、`backend/tests/*`（仅新增/必要更新） |
| frontend-editor | `frontend/src/pages/Resumes.vue`、`frontend/src/pages/resumeEditor.ts`（新增）、`frontend/src/pages/resumeEditor.spec.ts`（新增）、`frontend/src/pages/resumeSave.ts`、`frontend/src/pages/resumeSave.spec.ts` |
| frontend-studio | `frontend/src/pages/Documents.vue`、`frontend/src/pages/documentStudio.ts`（新增）、`frontend/src/pages/documentStudio.spec.ts`（新增） |
| docs | `docs/01`、`docs/02`、`docs/05`、`docs/07`、`docs/08`、`docs/09`、`docs/dev-log.md`、`docs/handoffs/2026-11-01-*.md` |
| Lead | `docs/handoffs/2026-11-01-resume-enhancement-contract.md`、`e2e/`、集成修复、最终验证 |

共用文件（如 `frontend/src/main.ts`、`package.json`、`AGENTS.md`）本批**不修改**；确实需要时先找 Lead。

---

## 7. 验证命令

```bash
# 后端（临时库，不碰开发库）
cd backend && .venv/Scripts/python.exe -m pytest -q

# 前端
cd frontend && npx vitest run && npx vite build

# E2E（Lead 负责，需要后端 + 前端 dev server）
cd backend && .venv/Scripts/python.exe ../e2e/run_e2e.py
```

验收基线：后端 pytest 全绿（基线 273 passed / 1 known fail：`test_content_audit_unconfigured_is_unavailable`，与本次无关）；前端 vitest 49 + 新增 spec 全绿；`vite build` 通过。

---

## 8. 禁止事项

- 不修改 `AGENTS.md`、`Vibe/`、`.env`、`.env.example`、CI 配置。
- 不删除/重写旧模板版本内容，不改历史迁移。
- 不引入新依赖、不引入第二套 UI 库/状态库。
- 不调用真实 Dify / 云模型 / 网络；测试只用 Mock/Fixture。
- 不写真实简历/JD/联系方式到日志、文档、测试夹具（用匿名样例）。
- 不绕过确认闸门：AI 与导出都不能写 confirmed。
