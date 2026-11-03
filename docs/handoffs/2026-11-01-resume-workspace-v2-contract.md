# 2026-11-01 简历工作台改造契约（v2）

> 状态：本批（用户当天第二轮反馈）的唯一契约来源；backend / frontend-shell / frontend-editor 三个施工方都以本文为准。
> 上一批契约：`docs/handoffs/2026-11-01-resume-enhancement-contract.md`（已实现，继续有效；本文只写增量与变更）。
> 决策：不新增模板版本（复用现有 6 套 v2/v1 模板），基础信息用「服务端拼好的带标签文本」渲染，避免再造 6 套模板。

---

## 0. 用户本轮 6 条诉求 → 实现映射

| # | 用户诉求 | 实现 |
| --- | --- | --- |
| 1 | 侧边栏「文档」不要了，移植到简历页；新建简历前先选模板；页面更丰富 | 删除 `/documents` 路由与导航（保留 redirect → `/resumes`）；导出面板与历史文档并入简历页；空态先选模板再创建 |
| 2 | 版本/确认区放最下面 | 顶部不再出现版本选择、确认勾选、删除；统一移到页面底部「版本与确认」卡片 |
| 3 | 版式设置：模块顺序改拖拽；删除小标题文案、标题与分隔线 | 删除整个「版式设置」面板；模块排序 = 模块卡片拖拽（手柄 + 键盘/移动端上下移按钮） |
| 4 | 基础信息：去掉个人简介、去掉照片形状；预览带字段标识；字段可自行添加/不添加 | 基础信息改为「字段小卡」：已添加字段可移除、可开关「显示标签」；年龄/工作年限为可选字段；照片固定方形；服务端拼接带标签的联系信息 |
| 5 | 空模块不展示，添加后按添加顺序展示 | 编辑器初始只有基础信息；「添加模块」后才出现模块卡片；顺序 = 添加顺序，可拖拽调整 |
| 6 | 实时预览：不要 1 秒延迟、不要刷新闪烁 | 新增 `POST /preview-html` 用**未保存的本地条目**渲染；前端用 shadow DOM 内联渲染 + 120ms 防抖，替换内容不重载 iframe |

---

## 1. 数据契约

### 1.1 `basics.data`（变更）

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

规则：
- 允许字段：`name`、`title`、`city`、`email`、`phone`、`age`、`years`；值都是字符串。
- `name` 始终展示（忽略 `show=false`）；其余字段 `show=false` 时服务端不输出。
- `label` 控制预览里是否带「电话：」这类前缀；`name` 默认不带标签。
- 缺省（旧数据没有 `fields`）：按上表默认值处理（`age`/`years` 默认不显示）。
- `photo` 规则沿用上一批契约（data URL ≤800,000 字符，超限丢弃）；**前端不再写入 `photo_shape`**，模板按 `rect` 渲染（服务端仍兼容旧 `round`）。
- `basics.summary`：编辑器不再写入；服务端保留「无 summary 模块时回退 basics.summary」的旧逻辑（兼容旧数据）。

### 1.2 `layout.data`（变更）

```json
{ "section_order": ["experience", "projects"], "template_version_id": "0000..." }
```

- `section_order`：**只包含已添加的模块**（summary/experience/projects/education/skills/honors 的子集），顺序 = 添加/拖拽顺序；服务端仍会把缺失 key 补到末尾（模板无数据不渲染）。
- `template_version_id`：本简历默认模板（创建时选择、之后可切换）。服务端投影忽略该字段，但 PUT 保存时原样保留（不做清洗），前端读取它决定预览/导出默认模板。
- **前端不再写入** `section_titles`、`title_color`、`line_color`、`line_width`、`show_lines`；服务端继续给默认值（兼容旧数据）。

---

## 2. 投影契约 `project_resume(version, allow_draft=False)`

`basics` 输出改为：

```json
{
  "name": "张明",
  "title": "后端工程师",
  "contact": "电话：13800000000 · 邮箱：z@example.com · 所在地：上海",
  "photo": "data:image/...",
  "photo_shape": "rect"
}
```

- `contact` 由已展示字段按固定顺序拼接：`phone → email → city → years → age`；**`title` 不参与 `contact`**（模板已有独立副标题槽，避免「后端工程师 · 求职意向：后端工程师」重复）。每项 `label=true` 时输出 `「标签：值」`，否则只输出值；空值跳过；分隔符 `" · "`。
- **标题隐藏时的兼容处理**：若 `title` 字段 `show=false`，把拼好的 `contact` 放进 `basics.title`、`basics.contact` 置空——这样现有模板的 `{{ basics.title }}{% if basics.contact %} · {{ basics.contact }}{% endif %}` 不会出现孤立的「 · 」。契约文档需注明这是投影层兼容，不是模板行为。
- `sections`/`layout`/`meta` 结构不变（`section_order` 仅影响顺序，函数仍补全 6 个 key）。
- 所有字段都不展示时：`contact` 为空、`title` 为空、模板只渲染姓名与照片。

---

## 3. 新端点：`POST /api/resume-versions/{vid}/preview-html`

用途：编辑器实时预览。用**请求体里的未保存条目**渲染，不写库、不改 revision。

请求：

```json
{
  "template_version_id": "可选；缺省用第一条已发布模板",
  "options": {"font_size": 10.5, "font_family": "Microsoft YaHei", "line_height": 1.55, "margin_mm": 16},
  "items": [{"item_type": "basics", "data": {}, "position": 0, "visible": true}]
}
```

- `items` 1–200 条，`extra="forbid"`；不校验 revision/status（草稿也要能预览）。
- 归属与软删除校验沿用 `active_resume_version`；模板不存在/未发布 → 400 `template_not_found` / `template_not_published`；HTML 超过 2MB → 400 `document_too_large`。
- 响应：`text/html`，与 `/preview`（已保存版本）使用同一 `render_html` + `project_resume` 管线。
- 实现建议：`project_resume` 增加可选 `items` 覆盖参数（或抽出 `project_items(items, allow_draft=True)`），`render_html(..., items=None)` 透传；**不要复制一份投影逻辑**。

---

## 4. 组件契约（frontend-shell 提供，frontend-editor 集成）

### 4.1 `frontend/src/components/TemplatePicker.vue`

```
props:  modelValue: boolean（对话框可见）、templates: TemplateOption[]、selected: string、
        title?: string（默认「选择简历模板」）、confirmText?: string（默认「使用此模板」）
emits:  update:modelValue(boolean)、update:selected(string)、confirm(versionId: string)
```
- 用 `documentStudio.ts` 的 `templateCards()`/`glyphFor()` 渲染 6 张缩略卡片；选中态 + 确认按钮；`confirm` 只回传 version_id。
- 空模板列表时显示空态文案，不崩。

### 4.2 `frontend/src/components/LivePreview.vue`

```
props:  versionId: string、items: SaveItem[]、templateVersionId?: string、
        fontSize?: number（10.5）、fontFamily?: string、lineHeight?: number、marginMm?: number（16）
expose: reload(): void
emits:  rendered(heightPx: number)
```
- 监听 props（deep）→ 120ms 防抖 → `POST /api/resume-versions/{vid}/preview-html`（body 见 §3）→ `DOMParser` 取出 `<style>` 与 `<body class/style>` → 写入组件内 **shadow root**（隔离应用 CSS），不再用 iframe。
- A4 纸面：内容宽度固定 794px，按容器宽度 CSS `transform: scale()` 自适应；`ResizeObserver` 跟随容器；内容高度变化时同步外层高度。
- 首次渲染显示 loading；后续更新**不得**清空/闪烁（只替换 shadow root 内容）；请求失败保留上一次内容 + 顶部小错误条；连续输入只发最后一次请求（序号丢弃过期响应）。
- 不在组件里写任何简历字段映射逻辑（服务端渲染）。

### 4.3 `frontend/src/components/DocumentPanel.vue`

```
props:  versionId: string、resumeTitle: string、templateVersionId: string、templates: TemplateOption[]、
        confirmed: boolean、options: {fontSize: number, fontFamily: string, lineHeight: number, marginMm: number}
emits:  update:templateVersionId(string)、update:options(StudioOptions)
```
- 控件：模板名（点击打开 TemplatePicker）+ 字号/字体/行高/页边距（沿用 documentStudio 常量 10–24mm）。
- 动作：生成 PDF（POST documents → 轮询 `/api/documents/{id}`）、下载 PDF、导出 Word（`docxUrl`）、历史文档列表（GET /api/documents，显示状态/页数/时间/下载）。
- 未确认版本：按钮 disabled + 提示「确认版本后才能生成 PDF」；生成中 loading；失败同页错误提示。
- 保留既有文案（「生成 PDF」「导出 Word」「历史」）以兼容 E2E。

> `frontend/src/pages/Documents.vue` 删除；其可复用逻辑并入以上组件（`documentStudio.ts` 保留并扩展）。

---

## 5. 简历页结构（frontend-editor，`Resumes.vue` 重写）

### 5.1 空态（无简历）
- 页头：标题 + 一句话说明 + 3 步提示（选模板 → 填内容 → 确认导出）。
- 主卡：输入简历标题 →「新建简历」→ 打开 TemplatePicker（6 套）→ 确认后 `POST /api/resumes` + 首保存写入 layout（含 `template_version_id` 与空 `section_order`）→ 进入编辑态。
- 模板选择结果必须持久化到 layout 条目（刷新后仍是同一模板）。

### 5.2 编辑态布局
```
页头：简历标题（草稿/已确认 badge）、模板名、字数、已添加模块数、完成度提示
主区：[左：基础信息 + 已添加模块卡片]   [右：LivePreview + 工具条]
右栏工具条：模板切换（TemplatePicker）、字号/页边距（折叠）、生成 PDF / 导出 Word（DocumentPanel）
底部：「版本与确认」卡片：版本选择 + 历史版本（恢复为草稿）+「我已核对」+ 确认版本 + 删除简历
```
- 顶部**不得**再出现版本选择/确认/删除。
- 五态：loading / empty / error / success / disabled（confirmed 只读）；≤1024px 上下堆叠，≤390px 单列。

### 5.3 基础信息（变更）
- 已添加字段按 2 列小卡展示：标签（字段名）+ 输入 + 「显示标签」开关 + 移除按钮（姓名不可移除、无标签开关）。
- 「添加字段」下拉：显示尚未添加的字段（求职意向/所在城市/邮箱/电话/年龄/工作年限）。
- 移除字段 = 从 `fields` 置 `show=false`（值保留，便于再加回来）；预览按 §2 过滤。
- 照片：上传/更换/移除，固定方形；无形状选择。
- 个人简介输入从基础信息移除（由「个人简介」模块负责）。

### 5.4 模块（变更）
- 初始不展示任何空模块卡片；「添加模块」下拉（个人简介/工作经历/项目经历/教育经历/专业技能/荣誉证书）添加后出现。
- 模块卡片头部：拖拽手柄 + 模块名 + 移除模块（有内容时确认后连同条目删除，并移出 `section_order`）。
- 拖拽排序：手柄原生拖拽（HTML5 DnD，桌面）→ 松手后按新顺序重排卡片与 `section_order`；同时保留键盘/移动端可用的「上移/下移」按钮（aria-label）。
- 删除「版式设置」面板（小标题/标题色/分隔线/粗细全部移除）。

### 5.5 预览与保存
- `LivePreview` 使用**本地编辑态 items**（未保存也能预览），120ms 防抖，无刷新闪烁。
- 保存仍为 900ms 防抖 PUT + revision 乐观锁；409/400 处理逻辑不变。
- 确认版本后页面只读；预览可继续查看。

---

## 6. 文件所有权

| 施工方 | 允许修改 |
| --- | --- |
| backend-v2 | `backend/app/services/documents.py`、`backend/app/services/render.py`、`backend/app/api/routes.py`、`backend/app/schemas/resume.py`、`backend/tests/*`（新增/必要更新） |
| frontend-shell | `frontend/src/App.vue`、`frontend/src/main.ts`、`frontend/src/pages/Documents.vue`（删除）、`frontend/src/pages/documentStudio.ts` + `.spec.ts`、`frontend/src/components/TemplatePicker.vue`（新）、`LivePreview.vue`（新）、`DocumentPanel.vue`（新） |
| frontend-editor | `frontend/src/pages/Resumes.vue`、`frontend/src/pages/resumeEditor.ts`、`resumeEditor.spec.ts`、`resumeSave.ts`、`resumeSave.spec.ts` |
| Lead | 契约、`e2e/run_e2e.py`、集成修复、最终验证；文档由 docs-writer 后续同步 |

---

## 7. 验收

```bash
cd backend && .venv/Scripts/python.exe -m pytest -q      # 基线 295 passed / 0 failed，不得新增失败
cd frontend && npx vitest run && npx vite build          # 基线 11 files / 100 tests
backend/.venv/Scripts/python.exe e2e/run_e2e.py          # Lead 跑，5/5（更新为在 /resumes 导出 PDF）
```

## 8. 禁止

- 不新增依赖、不引入拖拽/排序库（原生实现）、不新增模板版本、不改旧迁移。
- 不修改 `AGENTS.md`、`Vibe/`、`.env`、CI。
- 不调用真实 Dify/网络；不写真实简历/JD/联系方式到日志或测试夹具。
- 不复制后端投影到前端（预览必须走服务端渲染）。
- 不做用户未要求的：主题切换、多语言、模板市场、DOCX 多版式。
