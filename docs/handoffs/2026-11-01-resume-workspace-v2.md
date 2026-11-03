# 2026-11-01 简历工作台 v2 交接

> 状态：代码完成、集成验证通过（2026-11-01 第二轮），待用户做视觉/真实简历验收。
> 授权：用户 2026-11-01 第二轮反馈 6 条（文档页并入简历页、新建前选模板、确认区放底部、版式改模块拖拽并删小标题/配色/分隔线、基础信息字段模块化、实时预览无延迟不闪烁）。
> 契约：`docs/handoffs/2026-11-01-resume-workspace-v2-contract.md`（本批唯一契约来源）。
> 上一轮交接：`docs/handoffs/2026-11-01-resume-enhancement.md`（6 套模板 / 结构化编辑器 / DOCX 导出；本批在此基础上做产品化改造，模板与渲染管线未重写）。
> 范围：不新增依赖、不新增模板版本、不改迁移、不改 AI 生产路径。

---

## 1. 范围

本批只做简历页的产品化改造与实时预览链路：

1. 页面合并：删除独立「文档」页，导出/历史并入简历页；新建简历前先选模板。
2. 版式调整：版本/确认区移到底部；模块排序改为卡片拖拽；删除小标题/标题色/分隔线设置。
3. 基础信息：字段模块化（可添加/移除、标签开关）、新增年龄/工作年限、去掉个人简介与照片形状。
4. 空模块不展示，模块按添加顺序出现。
5. 实时预览：`POST preview-html` + shadow DOM 内联，120ms 防抖，无刷新闪烁。

不做：不改 6 套模板内容、不改旧迁移、不新增拖拽库、不做移动端拖拽手势、不改变 PDF/DOCX 的确认闸门。

---

## 2. 用户 6 条诉求 → 实现映射

| # | 用户诉求 | 实现 |
| --- | --- | --- |
| 1 | 侧栏「文档」不要了，移植到简历页；新建前先选模板；页面更丰富 | `main.ts` 删除 `/documents` 页面、保留 `redirect: '/resumes'`；`App.vue` 侧栏去掉「文档」；空态 3 步提示 + 「新建简历」→ `TemplatePicker`（6 张缩略卡）→ 创建后首保存写模板；导出面板与历史在简历页右栏；顶部增加字数/已添加模块/完成度与草稿/已确认标识 |
| 2 | 版本/确认区放最下面 | 顶部不再出现版本选择、确认勾选与删除；统一放底部「版本与确认」卡片（版本选择、历史版本恢复、核对勾选、确认、删除） |
| 3 | 版式设置改拖拽；删除小标题/标题/分隔线 | 删除整个「版式设置」面板；模块卡片左上角手柄原生 HTML5 DnD 排序，松手后重排卡片与 `section_order`；保留每卡「↑/↓」按钮（键盘/触屏/自动化可达） |
| 4 | 基础信息去掉个人简介与照片形状；预览带字段标签；字段可自行添加 | 基础信息改为 7 个字段小卡：姓名不可移除、其余可添加/移除；除姓名/求职意向外的字段可开关「显示标签」；新增年龄/工作年限（默认不显示）；照片固定方形；`contact` 由服务端按字段配置拼接（带标签）；个人简介只由模块负责 |
| 5 | 空模块不展示，添加后按添加顺序展示 | 编辑器初始只有基础信息；`layout.section_order` 只含已添加模块；「添加模块」下拉追加到末尾，顺序即添加顺序，可拖拽调整 |
| 6 | 实时预览：不要 1 秒延迟、不要刷新闪烁 | 新增 `POST /api/resume-versions/{vid}/preview-html` 用未保存本地条目渲染；前端 `LivePreview.vue` 用 shadow DOM 内联模板 HTML + 120ms 防抖，不再重载 iframe |

---

## 3. 关键契约（实现口径）

### 3.1 `basics.data`

```json
{
  "name": "张明",
  "title": "后端工程师",
  "city": "上海",
  "email": "z@example.com",
  "phone": "13800000000",
  "age": "28",
  "years": "5 年",
  "photo": "data:image/jpeg;base64,...",
  "fields": {
    "name":  {"show": true,  "label": false},
    "title": {"show": true,  "label": true},
    "city":  {"show": true,  "label": true},
    "email": {"show": true,  "label": true},
    "phone": {"show": true,  "label": true},
    "age":   {"show": false, "label": true},
    "years": {"show": false, "label": true}
  }
}
```

- 允许字段：`name`/`title`/`city`/`email`/`phone`/`age`/`years`，值均为字符串。
- `name` 始终展示（服务端忽略其 `show=false`）；其余字段 `show=false` 不输出。
- `label` 控制是否输出「标签：值」前缀；`name` 默认无标签；`title` 不参与 `contact`，故不提供标签开关。
- 缺省（旧数据无 `fields`）按上表默认值处理。
- `photo` 规则沿用上一轮（data URL ≤800,000 字符，超限整张丢弃）；前端不再写 `photo_shape`，模板按 `rect` 渲染，服务端仍兼容旧 `round`。
- `basics.summary` 编辑器不再写入；服务端保留「无 summary 模块时回退 `basics.summary`」以兼容旧数据。

### 3.2 `contact` 投影

- 顺序：`phone → email → city → years → age`；空值跳过；`label=true` 输出「标签：值」；分隔符 `" · "`。
- **`title` 不参与 `contact`**：6 套模板都有独立副标题槽，拼进去会重复。
- **title 隐藏兜底**：`title.show=false` 时把拼好的 `contact` 放进 `basics.title`、`basics.contact` 置空，避免模板副标题出现孤立的「 · 」。这是投影层兼容，不是模板行为。

### 3.3 `layout.data`

```json
{ "section_order": ["experience", "projects"], "template_version_id": "0000..." }
```

- `section_order` 只包含已添加模块（6 个 key 的子集），顺序=添加/拖拽顺序；服务端仍补缺失 key 到末尾（模板无数据不渲染）。
- `template_version_id` 是简历默认模板；投影忽略它，PUT 保存时原样保留。
- 前端不再写 `section_titles`/`title_color`/`line_color`/`line_width`/`show_lines`；服务端继续给默认值（兼容旧数据）。

### 3.4 新增端点 `POST /api/resume-versions/{vid}/preview-html`

请求：

```json
{
  "template_version_id": "可选；缺省用第一条已发布模板",
  "options": {"font_size": 10.5, "font_family": "Microsoft YaHei", "line_height": 1.55, "margin_mm": 16},
  "items": [{"item_type": "basics", "data": {}, "position": 0, "visible": true}]
}
```

- `items` 1–200 条，`extra="forbid"`；不校验 revision/status（草稿也可渲染）。
- 不写库、不涨 revision、不产生 `documents` 记录；与 `/preview`（已保存版本）共用 `render_html`/`project_resume` 管线（条目覆盖参数，不复制投影逻辑）。
- 响应 `text/html`；归属/软删除沿用 `active_resume_version`（404）；模板不存在/未发布 → 400 `template_not_found`/`template_not_published`；HTML 超 2MB → 400 `document_too_large`。

### 3.5 前端组件

| 组件 | 职责 |
| --- | --- |
| `TemplatePicker.vue` | 6 张版式缩略卡（`documentStudio.templateCards/glyphFor`），选中态 + 确认；确认只回传 `version_id`；空列表显示空态 |
| `LivePreview.vue` | 监听 items/模板/版式参数（deep）→ 120ms 防抖 → `POST preview-html` → `DOMParser` 取 `<style>`/`<body>` 写入 shadow root；A4 794px 按容器 `scale()`；序号丢弃过期响应；首次 loading、失败保留旧内容 + 错误条 |
| `DocumentPanel.vue` | 模板切换（打开 `TemplatePicker`）、版式微调（字号/字体/行高/页边距 10–24mm）、生成 PDF（POST documents → 轮询 `/api/documents/{id}`，最多约 45s）、下载 PDF、导出 Word（`docxUrl`）、历史文档（GET `/api/documents`） |

---

## 4. 实现落点（文件）

| 文件 | 变更 |
| --- | --- |
| `frontend/src/main.ts` | 删除 `/documents` 页面路由，保留 `redirect: '/resumes'` |
| `frontend/src/App.vue` | 侧栏移除「文档」导航项 |
| `frontend/src/pages/Documents.vue` | 删除 |
| `frontend/src/pages/Resumes.vue` | 重写为简历工作台：空态先选模板、基础信息字段卡、模块添加/拖拽/移除、底部版本与确认、右栏实时预览 + 导出面板 |
| `frontend/src/pages/resumeEditor.ts` | 字段定义与 `fields` 读写、`section_order` 增删/上下移/拖拽重排、`readLayout` 旧数据兼容、照片固定方形 |
| `frontend/src/pages/resumeSave.ts` | 保存前清洗 `photo_shape`；`layout` 只写 `section_order` + `template_version_id` |
| `frontend/src/pages/documentStudio.ts` | 新增 `previewRenderUrl`/`previewBody`/`PREVIEW_HTML_DEBOUNCE_MS=120`；模板卡片/缩略图/防抖沿用 |
| `frontend/src/components/TemplatePicker.vue`（新） | 模板选择对话框 |
| `frontend/src/components/LivePreview.vue`（新） | shadow DOM 实时预览 |
| `frontend/src/components/DocumentPanel.vue`（新） | 导出与历史面板 |
| `backend/app/services/documents.py` | `BASICS_FIELDS`/`BASICS_CONTACT_ORDER`/`BASICS_LABELS`/`BASICS_DEFAULT_FIELDS`；`_field_flags`/`_project_basics`；抽出 `project_items(items)`；`project_resume(..., items=None)` |
| `backend/app/services/render.py` | `render_html(..., items=None)` 透传条目覆盖 |
| `backend/app/api/routes.py` | `POST /resume-versions/{vid}/preview-html` |
| `backend/app/schemas/resume.py` | `PreviewRenderIn`（`extra="forbid"`、items 1–200） |
| `frontend/src/**/*.spec.ts` | `resumeEditor.spec.ts`（字段/`section_order`/拖拽重排）、`documentStudio.spec.ts`（`preview-html` URL/请求体/120ms 常量）、`resumeSave.spec.ts`（`photo_shape` 清洗）等共 121 tests |
| 后端测试 | 新增 `backend/tests/test_preview_live.py`（`preview-html` 渲染未保存条目/不写库、confirmed 版本+layout 覆盖、越权 404、模板错误码、items 1–200 与 `extra=forbid`、超大 HTML）；`test_documents.py`/`test_api.py` 同步字段投影与 layout 精简；共 305 passed |

数据库：**无新迁移**，head 仍为 `0018`（templates=6 / template_versions=9 / published=9）。

---

## 5. 验证证据（2026-11-01 第二轮，本机）

| 项 | 命令/方式 | 结果 |
| --- | --- | --- |
| 后端单测 | `cd backend && .venv/Scripts/python.exe -m pytest -q` | **305 passed / 0 failed**（52.67s） |
| 前端单测 | `cd frontend && npx vitest run` | **11 files / 121 tests passed** |
| 前端构建 | `cd frontend && npx vite build` | 通过（Resumes chunk 95.07 kB / gzip 30.91 kB） |
| E2E | `backend/.venv/Scripts/python.exe e2e/run_e2e.py` | **ALL PASS 5/5**（channel=chrome；流程「简历导出 PDF 与下载」改为在 `/resumes` 导出） |
| 浏览器 QA | 真前后端 + Chrome | 6 套模板可见；侧栏无「文档」；模板 picker 6 卡；预览无 iframe；实时预览延迟首次 3ms/修改后 189ms；模块拖拽可用（自动化 `drag_to` 不触发 HTML5 DnD，手动鼠标序列可重排；另有上移/下移按钮）；PDF 生成后历史显示「已生成」；390px 无横向溢出 |
| 接口 | `POST /api/resume-versions/{vid}/preview-html` | 未保存条目可渲染；不写库；draft 可渲染 |

说明：E2E 与浏览器 QA 使用隔离临时库；未对用户真实数据做写操作。真实 Dify 未运行，E2E 在 AI 关闭（确定性 fallback）下通过。

---

## 6. 已知限制（必须保留在文档/发布说明中）

1. **HTML 预览不分页**：内容超过一页时 A4 纸面自然向下延伸；分页以生成的 PDF 为准（`documents.page_count`）。
2. **`@page` 页边距在屏幕上不生效**：预览与 PDF 共用模板，但浏览器屏幕不应用打印页边距；页边距以导出 PDF 为准。
3. **生成 PDF 依赖 Worker 运行**：API 只创建 queued 文档记录，真正渲染由 Worker 执行；Worker 未启动时历史会停在排队/渲染中。
4. **拖拽仅桌面鼠标**：原生 HTML5 DnD；键盘/触屏用每张卡片的「↑/↓」按钮；Playwright 自动化 `drag_to` 不触发 HTML5 DnD。
5. **真实 Dify 未跑**：本批不涉及 AI；E2E 的 AI 路径仍为关闭状态。
6. **PDF 预览端点保留但未在页面使用**：`GET .../preview.pdf` 与 `previewUrl` 工具仍在（兼容/测试），导出面板不展示 PDF 预览。
7. 字体/行高/页边距仍是会话内参数，未写入版本；刷新后回到默认（10.5pt / 1.55 / 16mm）。
8. 旧 `photo_shape=round` 数据仍按圆形渲染，编辑器保存时会去掉该字段（下次保存后统一方形）。

---

## 7. 未完成 / 需要用户处理

1. 重启后端/前端后确认：侧栏无「文档」、`/documents` 跳转 `/resumes`、新建时先出模板选择器（PG 开发库已到 `0018`）。
2. 用真实简历核对：模块拖拽排序、字段添加/移除与标签开关、底部确认、导出 PDF/Word 的视觉效果。
3. 决定是否接受限制：HTML 预览不分页；`@page` 页边距屏幕不生效；PDF 需 Worker。
4. 决定是否移除 `preview.pdf`/`previewUrl`（当前页面不展示 PDF 预览）。
5. 首次 push/CI 与本批未提交工作树的提交策略（本批改动未提交）。

---

## 8. 文档对应

- `docs/01` §7.1/§8.1/§8.2/§9.2/§9.6/§10.3/§10.7/§10.9/§12.3/§12.7/§15.1/§17.3：页面地图/导航、工作台、基础信息、实时预览、文档工作室并入、验收与变更记录。
- `docs/02` §4.6/§4.29/§6.4/§11.2/§12.2：数据契约、投影、实时预览、API（含 `preview-html`）。
- `docs/05` `FUT-09`/`FUT-18`：实现状态与第二轮删除三项版式设置的说明。
- `docs/07` §2.1/§5.2/§7.1/§7.2：前端预览技术（shadow DOM 内联、120ms 防抖）、无新增依赖。
- `docs/08` §2/§3/§8.3/§9：分域状态、差异 X03/S08、证据快照与更新记录。
- `docs/09` §0.2/§3/§4/§5/§8：v2 增量验收、检查命令、门禁、红线、待用户完成。
- `docs/dev-log.md`：2026-11-01 第二轮记录（追加）。

---

## 9. 回滚

- 迁移：无新迁移，无需回滚数据库。
- 代码：切回本批之前的 `develop` 提交；不要 `reset --hard` 覆盖未提交改动。页面合并回滚会恢复 `/documents` 页面与导航项，`preview-html` 端点随之移除，前端需同时回退 `LivePreview`/`DocumentPanel`/`Resume.vue`。
- 数据：本批只改变 `basics.data.fields` 与 `layout.data` 的写入形态；旧数据投影有默认值兜底，回滚代码不会让旧简历无法打开。已保存的 `fields`/`template_version_id` 在旧代码中被忽略，不丢正文。
