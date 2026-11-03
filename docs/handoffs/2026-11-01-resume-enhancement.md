# 2026-11-01 简历能力增强交接

> 状态：代码完成、集成验证通过（2026-11-01），待用户做视觉/真实简历验收。
> 授权：用户 2026-11-01 明确选择「B. 完整：功能模块 + 预览 + 模板 6 套 + 照片 + 模块排序/标题配色 + DOCX 导出」。
> 契约：`docs/handoffs/2026-11-01-resume-enhancement-contract.md`（本批唯一契约来源）。
> 参考实现：`D:\resume-builder\resume-builder`（只借鉴版式与交互思路，不复制代码结构）。
> 路线图：模板 6 套与有限模板定制属 `docs/05` 的 `FUT-09`/`FUT-18`，本批为**按用户指令提前实现**；两份文档均已保留原规划并标注提前落地。

---

## 1. 范围

本批只做简历能力增强，不改 AI 生产路径、不改技术栈、不新增依赖、不新增任务类型：

1. 结构化编辑器：分区表单、照片（方形/圆形）、模块排序、小标题、标题色、分隔线颜色/粗细/显示开关。
2. 6 套模板：经典单栏、现代双栏、技术紧凑版（各新增 v2）；现代简约、优雅知性、开放两栏（新增 v1）。
3. A4 预览：编辑器实时预览改为服务端模板 HTML；文档工作室预览仍为 PDF。
4. DOCX 导出：新增只读端点，通用单栏版式。
5. 数据：`honor`/`layout` 两种 `item_type`；`basics` 增加可选照片字段。

不做：不改旧模板 v1 内容、不改历史迁移、不做用户级模板版本/模板市场、不做 DOCX 版式复刻、不引入新前端/后端依赖。

---

## 2. 契约要点（实现口径）

### 2.1 数据

| 位置 | 内容 |
| --- | --- |
| `ResumeItem.item_type` | 新增 `honor`（`title`/`description`/`period`，`text` 作描述兜底）、`layout`（版式设置，只认第一条） |
| `basics.data` | 新增可选 `photo`（`data:image/(jpeg|png|webp);base64,`，≤800,000 字符，不合规整张丢弃）、`photo_shape`（`rect`/`round`，默认 `rect`） |
| `layout.data` | `section_order`（6 个 key 白名单、去重、按默认顺序补齐）、`section_titles`、`title_color`/`line_color`（`#rrggbb`）、`line_width`（0–3）、`show_lines`（false 与 `line_width=0` 等价） |
| 默认顺序/小标题 | `summary/experience/projects/education/skills/honors`；小标题：个人简介/工作经历/项目经历/教育经历/专业技能/荣誉证书 |

### 2.2 投影 `project_resume(version, allow_draft=False)`

- 在现有结构上扩展：`basics.photo/photo_shape`、`sections.honors`、`layout{sections[{key,title}], title_color, line_color, line_width, show_lines}`。
- `layout.sections` 已完成排序与小标题合并，模板只遍历，不自行决定顺序。
- `allow_draft=True` 仅 HTML 预览可用；PDF/DOCX 保持默认拒绝 draft。
- 未知 `item_type` 仍不进入模板。

### 2.3 模板

- `0018_resume_templates`：3 套旧模板各新增 v2 + 3 套新模板 v1，全部 `published=true`；旧 v1 行零改动。
- `list_published_templates` 改为每个模板只返回最新发布版本，`GET /api/templates` 仍返回 6 条。
- 模板只用系统字体，无 `@import`/`url()`/`<script>`/表单；根节点用 CSS 变量 `--accent`/`--line`/`--line-width`；照片 `<img class="photo {{ shape }}">`；分隔线由 `layout.show_lines` 控制。
- 旧 v1 模板不渲染照片/荣誉——历史文档按旧版式复现，新功能只对 v2/新模板生效。

### 2.4 API

| 端点 | 行为 |
| --- | --- |
| `GET /api/templates` | 6 条，每套取最新发布版本 |
| `GET /api/resume-versions/{vid}/preview` | 返回模板 HTML（`text/html`），**允许 draft**；query：`template_version_id`/`font_size`/`font_family`/`line_height`/`margin_mm` |
| `GET /api/resume-versions/{vid}/preview.pdf` | 只接受 confirmed |
| `GET /api/resume-versions/{vid}/docx` | 只接受 confirmed + owner；`attachment` DOCX |
| `POST /api/resume-versions/{vid}/documents` | `options` 含 `margin_mm` |

DOCX 失败语义：非 confirmed → 400 `confirmed_version_required`；模板不存在/未发布 → 400 `template_not_found`/`template_not_published`；无权或版本不存在 → 404（不泄露存在性）。

### 2.5 前端

- `/resumes`：宽屏左编辑右 A4 预览，≤1024px 上下堆叠，≤390px 单列；保存沿用 revision 乐观锁 + 900ms 防抖；`layout`/`honor` 随 `items` 整体替换提交；draft 可预览并提示“草稿预览，确认后导出”。
- `/documents`：6 张模板卡片（版式缩略图）、字体/字号/行高/页边距（10–24mm，默认 16）、生成 PDF、导出 Word；预览与生成共用同一组参数。

---

## 3. 实现落点（文件）

| 文件 | 变更 |
| --- | --- |
| `backend/app/services/documents.py` | `LAYOUT_SECTION_KEYS`/默认小标题/颜色与照片校验；`_layout`/`_photo`；`project_resume` 扩展；`list_published_templates` 每模板取最新版 |
| `backend/app/services/render.py` | `render_html(..., allow_draft=)`；`_render_options` 支持 `margin_mm`（10–24） |
| `backend/app/services/resume_docx.py`（新增） | `build_resume_docx`：通用单栏、微软雅黑 `eastAsia`、A4 16mm、按 `layout.sections` 顺序 |
| `backend/app/api/routes.py` | `GET /preview` 改为模板 HTML（allow_draft）；新增 `GET /docx`；`_resolve_template_version`/`_preview_options` |
| `backend/alembic/versions/0018_resume_templates.py`（新增） | 6 条模板版本 + 3 套新模板；可 upgrade/downgrade |
| `frontend/src/pages/Resumes.vue` | 结构化编辑器、照片、版式面板、A4 模板 HTML 预览 |
| `frontend/src/pages/resumeEditor.ts`（新增） | 分区定义、layout 读写兜底、条目增删/移动/显隐、照片校验与 canvas 压缩 |
| `frontend/src/pages/resumeSave.ts` | `buildSaveItems` 携带 `layout` 条目 |
| `frontend/src/pages/Documents.vue` | 6 张模板卡片、页边距滑块、导出 Word |
| `frontend/src/pages/documentStudio.ts`（新增） | 模板卡片/缩略图、预览与 DOCX URL、防抖、页数文案 |
| 测试 | `backend/tests/test_resume_layout.py`、`test_resume_docx.py`、`test_templates_v2.py`、`test_template_compact.py`、`test_documents.py`、`test_api.py`；`frontend/.../resumeEditor.spec.ts`、`documentStudio.spec.ts`、`resumeSave.spec.ts` |

数据库：`0018` 后 `templates=6 / template_versions=9 / published=9`；用户开发库（PostgreSQL `career_studio`）已由 Lead 执行 0018。

---

## 4. 验证证据（2026-11-01，本机）

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 后端单测 | `cd backend && .venv/Scripts/python.exe -m pytest -q` | **295 passed / 0 failed**（46.87s） |
| 前端单测 | `cd frontend && npx vitest run` | **11 files / 100 tests passed** |
| 前端构建 | `cd frontend && npx vite build` | 通过（Resumes chunk 56.14 kB / gzip 18.20 kB） |
| E2E | `backend/.venv/Scripts/python.exe e2e/run_e2e.py` | `ALL PASS: 5/5`（channel=chrome；AI 关闭走确定性 fallback） |
| 迁移往返 | 临时库 upgrade/downgrade | `upgrade head` → 6/9；`downgrade 0017` → 3/3；再 upgrade → 6/9 |
| 接口 | `GET /preview`、`GET /docx` | 10.5KB 模板 HTML（含 `<section>`）；40KB PK zip |
| 视觉 QA | 临时 SQLite + 真前后端 + Chrome 截图 | 6 套预览版式结构互不相同；`/resumes` 照片/顺序/小标题/配色生效；`/documents` 6 卡片；390px 单列正常 |

说明：基线 294 passed + 1 known fail（`test_content_audit_unconfigured_is_unavailable`）源于本机 `.env` 配了 `DIFY_CONTENT_AUDIT`；Lead 已在 `backend/tests/conftest.py` 清空 `DIFY_CONTENT_AUDIT_*`（与 cover/interview/profile 同组），修复环境漂移后全绿。

---

## 5. 已知限制（必须保留在文档/发布说明中）

1. **DOCX 是通用单栏版式**，不复刻 6 套模板；不分页脚、不还原照片圆形/方形。
2. **旧 v1 模板内容零改动**，仍不渲染 `photo`/`honor`；历史文档按旧版式复现，新功能只对 v2/新模板生效。
3. 照片 data URL ≤800,000 字符，超限静默丢弃；HTML 总大小上限 2MB，照片接近上限时 preview 可能 400 `document_too_large`。
4. 真实 Dify（含 A6-CONTENT）未配置、未跑；E2E 只在 AI 关闭时通过。
5. E2E/视觉 QA 使用临时库，未对用户真实数据做操作。
6. 编辑器条目排序为上移/下移，不是拖拽；编辑器实时预览字号/页边距固定 10.5pt/16mm（字号/页边距在文档工作室调整）。
7. 像素级字体回归（逐字对比）未做。

---

## 6. 未完成 / 需要用户处理

1. 重启本地后端/前端后确认 6 套模板可见（PostgreSQL 迁移已由 Lead 执行到 0018）。
2. Dify 四套 workflow 的导入/发布/Key 配置（尤其 `content_audit_v1`），否则 A6 审计不生效。
3. 用真实简历核对照片、模块排序、导出 DOCX 的视觉效果；DOCX 目前只用 `python-docx` 断言过内容与顺序，**未用 Word/WPS 打开验收**。
4. 决定是否接受两项限制：DOCX 单栏通用版式；旧 v1 模板不渲染照片/荣誉。
5. 首次 push/CI 与本批未提交工作树的提交策略（本批改动未提交）。

---

## 7. 文档对应

- `docs/01` §7.1/§8/§9.6/§10.3/§10.7/§10.9/§12.3/§12.7/§15.1/§16.3/§17.3：产品行为、页面、模板视觉、验收与变更记录。
- `docs/02` §4.6/§4.17/§4.18/§4.28/§6.4/§11.1/§11.2/§11.7/§12.2：数据契约、投影、模板版本化、预览与 DOCX、API。
- `docs/05` `FUT-09`/`FUT-18`：原规划 + 提前落地标注。
- `docs/07` §1/§6.1/§7：依赖说明、预览与 DOCX 管线。
- `docs/08` §3/§4/§7/§8/§9：差异 X02/A07/D04/S05/S06/S07、状态表、证据快照、更新记录。
- `docs/09` §0/§3/§4/§5/§8：增量验收、自动检查、Step 门禁、红线、待用户完成。

---

## 8. 回滚

- 迁移：`alembic downgrade 0017` 删除 0018 插入的 6 条版本与 3 套新模板；若已有 `documents` 引用新版本，外键会阻止删除（有意保护历史 PDF 的模板引用），需先处理引用。
- 代码：切回本批之前的 `develop` 提交；不要 `reset --hard` 覆盖未提交改动。
- 数据：旧 v1 模板与历史文档未改动，回滚不影响既有 PDF 复现。
