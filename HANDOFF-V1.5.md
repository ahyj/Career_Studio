# Career Studio 交接文档（V1.5 → V1.6）

> 日期：2026-11-04
> 分支：`develop`
> 当前代码 HEAD：见 `git log -1`（2026-11-04 存档；上一批 V1.6 为 `c25b348`）
> 验证状态：**2026-11-04 的改动尚未运行 pytest/vitest/build/e2e**。最后一次完整门禁是 2026-11-03 岗位页轮：后端 **313 passed / 0 failed**、前端 **12 files / 133 tests**、`vite build` 通过、E2E **5/5**；之后的大改不沿用这个结论。
> 结论：**V1.6/V1.7 迭代代码已可演示，但未跑门禁；岗位/匹配/对比/批量/建议审核前端已下线，投递改为独立记录；确认/导出入口仍缺，主链路仍断。当前状态是“可演示、不可宣称验收通过”。**

---

## 0. V1.6 当前交接（2026-11-03，先读）

### 0.1 交付范围

- **简历列表 `/resumes`**：空态三步引导 + 新建/上传 PDF（文件名命名）；有简历时卡片展示服务端模板缩略图、名称、最后修改时间、编辑按钮；右上角「⋯」支持复制/重命名/删除，删除二次确认。
- **简历编辑 `/resumes/:id`**：只保留左编辑 + 右实时预览；左上「返回」；无页头统计、无版本与确认卡片、无导出面板；编辑后 900ms 防抖自动保存（revision 乐观锁）。
- **编辑器细节**：基础信息默认只展示姓名/求职意向/邮箱/电话（城市默认隐藏）；「管理字段」可选显示/隐藏，新增「主页/博客」字段；照片框 3:4 且 `object-fit: contain`；工作/项目经历用「描述」而不是 bullets；时间统一年月选择器并支持「至今」；模块用一个大盒子+横线分隔，模块管理在右上角且整行可拖拽。
- **预览**：A4 单页视图，页边距与 PDF 同为 16mm；支持 50%–200% 缩放（无重置按钮）；预览顶栏可切换模板（9 套）；模板弹窗横向滑动选择。
- **岗位 `/jobs`**：公司名、JD 文字/图片、新建弹窗、左栏分页、岗位内容弹窗（确认/取消）。
- **外壳**：移除顶部面包屑/日期/铃铛栏；桌面侧栏可折叠（只隐藏文字，保留纵向占位）；页面内容尽量铺满视口。

### 0.2 数据与迁移

- `0018_resume_templates`：6 套旧模板体系（保留）。
- `0019_job_company_jd_image`：`jobs.company`、`job_versions.jd_image`。
- `0020_resume_updated_at`：`resume_versions.updated_at`，供列表“最后修改时间”。
- `0021_resume_templates_reference`：新增参考项目 9 套模板（bizblue/open/titlebg/titlebglight/clean/classic/modern/elegant/compact）；旧 6 套模板版本仅 `published=False`，HTML/CSS 不动。当前 PG 开发库已到 **0021**。
- 基础字段：后端投影新增 `website`（标签「主页/博客」），`city` 默认不可见；简历复制/重命名端点：`POST /api/resumes/{id}/copy`、`PATCH /api/resumes/{id}`。
- 兼容：`preview`/`preview-html`/`preview.pdf`/`docx` 允许显式引用已下架旧模板，保证旧简历可看；新建文档仍拒绝未发布模板。

### 0.3 现在不能用/没验证的（重要）

1. **新简历没有确认入口**：编辑器不再提供“确认版本”，新简历永远是 draft；岗位匹配、PDF/Word 导出、投递都要求 confirmed，因此这条主线对新简历中断。旧 confirmed 版本仍能查看/通过 API 导出。
2. **编辑器没有导出入口**：`DocumentPanel` 已不在简历页使用；PDF/Word/历史目前没有 UI 入口。
3. **本批未跑门禁**：pytest/vitest/build/e2e 均未运行；9 套模板只做了 Jinja 冒烟，未做真实 Chromium 分页/视觉验收；E2E「简历导出 PDF」流程因导出按钮移除已失效。
4. **项目/工作描述**：模板宏仍按一条 `<li>` 渲染描述，没有项目符号去除/段落化；要彻底改需新增模板版本迁移。
5. **文档**：`01/02/04/05/07` 历史正文仍保留 6 套/旧导出描述，但文首已加 V1.6 现状提示；`08`（§8.5）与 `09`（§0.4）已补本批状态；`00` 已加当前现状基线。历史段落按“文献保留”处理，未逐段重写。

### 0.4 建议下一步（按优先级）

1. 决定「确认/导出」入口放哪：推荐在简历列表卡片菜单或编辑页角落恢复一个明确的“确认用于匹配/导出”，否则主流程断。
2. 跑一次后端 pytest、前端 vitest/build、E2E；同步修 E2E 文档导出流程与模板数量断言。
3. 用真实 Chromium 检查 9 套模板的 A4 分页、照片、页边距与字体；必要时新增模板 v2 渲染段落描述。
4. 决定是否补充图 2 的更多模块类型（兴趣爱好/实习经历等）；当前只有 6 类模块。
5. 统一文档中仍残留的 6 套模板/旧导出描述，并决定是否提交本轮文档改动。

### 0.5 关键文件

- 前端：`frontend/src/pages/ResumeList.vue`、`Resumes.vue`、`Applications.vue`、`App.vue`、`components/{LivePreview,TemplatePicker,RichTextEditor}.vue`、`styles/shell.css`。
- 后端：`backend/alembic/versions/0018`–`0022`、`services/{resumes,documents,render,resume_extract,applications}.py`、`api/routes.py`。
- 文档：`docs/08`（实现状态单一事实源）、`docs/09`（验收）、`docs/dev-log.md`、`docs/handoffs/2026-11-03-*`。

### 0.6 2026-11-04 增量（当前代码之后、未提交）

- **功能下线**：岗位与匹配、岗位对比、批量匹配、建议审核的前端页面/路由/导航已删除；`/api/jobs`、`/api/matches` 等后端 API/模型/数据保留未删（避免破坏旧数据与后续重加）。Workspace 不再请求岗位/匹配接口。
- **投递改造**：迁移 `0022` 新增来源/公司/JD（文字或图片）/简历 PDF 附件/打招呼语/自我介绍字段；旧 job/resume 列改为可空，`POST /applications` 可直接创建独立记录；新增 `GET /files/{fid}/download` 下载 PDF。前端 `Applications.vue` 已重写为列表 + 新建弹窗 + 状态更新/历史。
- **简历导入修正**：PDF 解析器不再把项目内「简介：」误当章节、按日期拆分多个项目、合并折行技术栈、教育专业去掉主修课程长尾；旧草稿需重新上传。
- **体验**：Element Plus 配置 `zh-cn`（月份中文数字）；新增轻量富文本编辑器（加粗/斜体/下划线/列表/撤销重做）+ 后端 `_rich_text` 白名单 + DOCX 去标签；预览层提高章节标题/条目标题/时间/技能标签字重与字号。
- **验证**：未跑 pytest/vitest/build/e2e；仅 py_compile/app import、SFC 解析、PDF 样本解析对比、迁移 `0022` 已应用到 PG。
- **遗留**：后端四功能代码与旧数据仍在；投递页旧记录只能展示 `document_id` 的旧 PDF 链接；富文本暂不支持颜色/字号；本项目尚无确认/导出入口，主链路仍断。

---

## 1. 一句话现状

> **以下为 V1.5 历史交接，保留原文；当前状态以 §0 为准。**


V1.5 的 FUT-10 → FUT-15 都已有可操作的后端、前端、测试和文档；Dify 的求职信/面试准备/资料补全三套 workflow 已完成真实 smoke；A6-CONTENT 只有资产和可选接入，**尚未在本地 Dify 配置**。

---

## 2. 已完成内容

### 2.1 V1.5 六项功能

| 功能 | 已完成 | 关键入口 |
| --- | --- | --- |
| FUT-10 投递分析 | 漏斗/渠道/阶段耗时/小样本提示/岗位与简历版本分组/CSV/XLSX 导出 | `/applications`、`application_stats.py`、`application_export.py` |
| FUT-11 求职信 | 确定性模板生成、段落来源 ID、编辑保存、Markdown 导出、Dify `cover_v1` 可选接入、A6 可选审计 | `/applications` 求职信抽屉、`cover_letters.py` |
| FUT-12 面试准备 | 5–8 个问题、STAR 提纲、需补事实、用户标注（待标注/不会/需补事实/已准备）、Dify `interview_v1` 可选接入 | `/applications` 面试准备抽屉、`interview_preps.py` |
| FUT-13 资料补全 | 从匹配缺口生成具体问题、回答生成新 draft、原 confirmed 不变、Dify `profile_v1` 可选接入 | `/compare` 补全资料弹窗、`profile_completion.py` |
| FUT-14 批量匹配 | 批量粘贴 JD、批量创建岗位草稿、同一 confirmed 简历批量匹配、逐条失败、结果排序、0 次 AI 成本提示 | `/batch`、`batch.py` |
| FUT-15 管理员 | 用户元数据、停用/启用、重置临时密码、撤销会话、审计事件、备份状态 | `/admin`、`admin.py` |

### 2.2 Dify 接入

- 资产在 `infra/dify/`：cover / interview / profile / content_audit 均有 prompt、spec、contract、eval、DSL。
- 后端配置：
  - `DIFY_COVER_*`
  - `DIFY_INTERVIEW_*`
  - `DIFY_PROFILE_*`
  - `DIFY_CONTENT_AUDIT_*`
- 行为：
  - 四要素（Key/版本/已发布/已评估）齐全才尝试 Dify。
  - 严格 Pydantic Schema + 来源 ID 校验。
  - 失败/未配置回退确定性模板，并返回 `ai_fallback` 等 warnings。
  - 仍只生成 draft，不写 confirmed、不改匹配分数。
- A6-CONTENT：
  - 后端已接 `content_audit_v1`、`ContentAuditOut`、`audit_content()`。
  - `blocked` 时 cover/interview/profile 丢弃 AI 内容并回退模板。
  - **未配置时内容仍生成，但不审计。**

### 2.3 真实 Dify smoke

已对本地 Dify 用匿名样例执行（不读业务库）：

| workflow | 结果 |
| --- | --- |
| `cover_v1` | OK，返回 paragraphs/caveats，来源 ID 真实 |
| `interview_v1` | OK，返回 questions/weaknesses，缺失 STAR 留空且 need_fact=true |
| `profile_v1` | OK，返回缺口问题，requirement_id/status 与输入一致 |
| `content_audit_v1` | **未配置**，未跑真实审计 |

脚本：`backend/smoke_dify_v15.py`（手动执行，不进 CI）。

### 2.4 浏览器 E2E 与 CI

- E2E 投递流程覆盖：
  - 打开求职信 → 空态生成 → 断言正文；
  - 打开面试准备 → 生成/加载 → 点“不会” → 保存 → 验证“已保存”。
- `E2E_REAL_DIFY=1` 从根 `.env` 读取 `DIFY_*`，真实 Dify E2E 5/5 通过。
- 默认 E2E 强制关闭 Dify，验证确定性 fallback，5/5 通过。
- CI 后端加入 `python -m compileall -q backend/app backend/tests`；未引入 ruff/ESLint。
- **首次 push 后的 CI 尚未实跑。**

### 2.5 文档

- `docs/05`、`docs/08`、`docs/09` 已同步 V1.5 状态与测试计数。
- `docs/handoffs/2026-10-27-dify-v15.md` 记录 Dify 资产、真实 smoke、A6 缺口。
- 本文件为根目录交接文档。

---

## 3. 尚未完成

### P0：必须由用户处理

1. **四套 Dify DSL 的导入/发布状态需要确认**
   - cover/interview/profile 已做真实 smoke，但需确认本地 Dify 中“已发布版本”与仓库 DSL 一致。
   - `content_audit_v1` 尚未导入/发布/配置 Key。
2. **A6 真实闭环未完成**
   - `DIFY_CONTENT_AUDIT_*` 为空；未配置时不审计。
   - `blocked` 回退仅由单元测试覆盖（`test_cover_letter_falls_back_when_content_audit_blocks`），未跑真实 A6。
3. **手写 DSL 未重新导出覆盖**
   - cover/interview/profile/content_audit 的 YAML 是手写导入模板；发布后应重新导出覆盖，避免结构漂移。
4. **首次 push / CI**
   - 尚未 push；CI 的 pytest、迁移往返、PG、前端、E2E 未在远端实跑。

### P1：功能增强

5. FUT-11：PDF/DOCX 导出、历史版本切换、逐句确认。
6. FUT-12：练习记录/结果保存、导出；`practice_status` 只存在 questions JSON，无独立历史表。
7. FUT-13：回答分类（目前只作为 summary 条目）、历史/审计。
8. FUT-14：任务化/取消/重试/分页；未接批量 JD 解析（WF-02）；成本只是提示，不是真实账单。
9. FUT-15：备份只显示状态，不能执行/恢复；无账号创建/删除；审计无筛选/导出。
10. A8 投递策略摘要未做。
11. 内容生成仍在 API 线程内同步调用；Dify 慢时会占请求时间。

### P2：质量与发布

12. 真实 A6 浏览器流程未跑；资料补全的浏览器 AI 流程未加，只做了接口 smoke。
13. CI lint 仅 `compileall`，没有 ruff/ESLint/pyright。
14. `profile_completion`、`content_audit` 的 task_type 尚未写入 `docs/07` 冻结表。
15. `docs/08` 顶部证据快照仍是旧 HEAD，后续收口时可更新到 `605fadc`。

---

## 4. 之前踩过的坑

> 这一节是给接手者的“避坑清单”，按“现象 → 原因 → 处理/遗留”记录。

### 4.1 子代理无产出 / 上下文混乱

- **现象**：P0 后端子代理长时间没有文件；本轮两个 workbuddy 子代理在产出前失败退出，其中一个停在 README 收尾。
- **原因**：子代理上下文过长/运行中断，失败信息不足。
- **处理**：先写交接文档，再派新子代理；本轮最终由 Lead 接管，未丢文件。
- **遗留**：用户要求 workbuddy 使用 `workbuddy-global/deepseek-v4.1-flash`；本次两个子代理均未产出，不能把实现归功于它们。

### 4.2 Dify `instruction` 类型冲突

- **现象**：后端把 `instruction` 包成 `{"text": ...}`，但 V1.5 DSL 的 Start 变量是 `paragraph`（字符串）。
- **原因**：沿用了 A6 `fact_audit_v1` 的 json_object 包装逻辑。
- **处理**：cover/interview/profile 三套不再包装 `instruction`；`resume/job/match` 仍按 json_object 包数组。
- **验证**：`test_dify_transport.py` 已断言 instruction 保持字符串。
- **遗留**：`content_audit_v1` 的 `instruction` 也是 paragraph，已按同规则不包装。

### 4.3 A6 不能直接审计内容

- **现象**：原 `fact_audit_v1` 只接受单条 suggestion，无法审计求职信段落/面试问题/STAR。
- **原因**：输入输出形状不同。
- **处理**：新增独立 `content_audit_v1` 资产和后端可选调用；不替代 `fact_audit_v1`。
- **遗留**：A6-CONTENT 尚未配置，真实审计未跑。

### 4.4 E2E locator 冲突

- **现象**：新增“求职信”后，`page.get_by_role("button", name=re.compile("^历史"))` 之类 locator 可能命中多个 `.link`。
- **原因**：投递卡片里多个 `.link` 按钮。
- **处理**：用按钮文字正则/精确 role 定位；历史按钮改为 `^历史`。
- **另一例**：保存面试准备后检查 `.notice`，`document.querySelector('.notice')` 命中页面旧提示（“已更新为已投递”），导致误判保存失败。
- **处理**：改为检查所有 `.notice` 中是否存在包含“已保存”的元素。

### 4.5 E2E 设置页 workflow 数量变化

- **现象**：新增 cover/interview/profile/content_audit 后，设置页卡片从 3 变 7，旧 E2E 断言 3 失败。
- **处理**：E2E 改为断言 7。
- **注意**：以后新增 workflow 必须同步 E2E 数量与设置页类型。

### 4.6 端口冲突

- **现象**：开发服务常用 8000/5173；E2E 若复用会污染开发库。
- **处理**：E2E 固定 `8010` API、`5180` Vite，临时 SQLite。
- **注意**：不要为了跑 E2E 去停开发服务；端口已隔离。

### 4.7 异步任务测试互相污染

- **现象**：
  - `test_notifications` 偶发失败，因为队列里有其他测试的 running/queued 任务。
  - 异步删除测试留下 queued 任务占位 owner，导致后续 `test_api` 404。
  - 异步导出在 `AUTH_DISABLED` 下没有真实用户，找不到 owner。
- **处理**：
  - 通知测试只选择 `task_succeeded` 且 body 含 `extract_file` 的事件；测试前清队列并取消 running。
  - 异步删除测试把任务标记 succeeded。
  - 导出测试显式 seed `User(id="local-owner")`。
- **注意**：任务表是全局共享的，测试要么隔离 DB，要么清队列/显式结束任务。

### 4.8 `openpyxl` 缺失

- **现象**：FUT-10 XLSX 导出失败。
- **处理**：`uv add openpyxl`，已进 `pyproject.toml` / `uv.lock`。
- **注意**：CSV 不需要 openpyxl，XLSX 才需要。

### 4.9 Dify 配置判断容易误判

- **现象**：只配 Key 不代表可用；`workflow_configured` 需要 Key + Version + Published + Evaluated 四要素。
- **处理**：四要素齐全才调用；设置页显示每套状态；失败回退。
- **注意**：`.env` 不入库；不要用 `git clean` 清 `.env`。

### 4.10 终端编码乱码

- **现象**：PowerShell 输出中文/JSON 乱码。
- **原因**：控制台编码/字体，不是数据损坏。
- **处理**：以 JSON 解析/接口响应为准，不要因终端乱码判定 Dify 输出失败。
- **注意**：E2E 日志也可能有编码噪声。

### 4.11 后台服务被手动停止

- **现象**：`uvicorn --reload` 与 `python -m app.tasks.worker` 先后被取消，状态显示 killed。
- **原因**：用户/会话手动停止。
- **处理**：两者是独立进程；API 停止不影响 DB，Worker 停止只会让异步任务排队。正常重启即可。
- **注意**：不要误判为崩溃；看日志是否有 exception。

### 4.12 `git clean -ndX` 会列出真实数据

- **现象**：`git clean -ndX` 列出 `.env`、`backend/career_studio.db`、`storage/`、`backups/`、`Vibe/`、`samples/ocr/*.pdf`。
- **原因**：这些被 `.gitignore`/局部 ignore，但属于数据或只读材料。
- **处理**：只清 `__pycache__`、`.pytest_cache`、`frontend/dist` 等生成物；**不要执行 `git clean -fdX`**。
- **注意**：保留 `.venv`/`node_modules` 时项目仍可开发；删了需重装。

### 4.13 `practice_status` 的兼容

- **现象**：新增字段后，旧测试/旧 questions JSON 没有该字段。
- **处理**：Schema 默认 `todo`；前端 normalize 保留该字段；旧数据读取自动补默认。
- **注意**：不要把它误当成 AI 结论；这是用户标注。

### 4.14 演示/真实 Dify 混用

- **现象**：CI 不应调用真实 Dify，但本地手测需要真实配置。
- **处理**：CI/E2E 默认清空 Dify；`E2E_REAL_DIFY=1` 才读根 `.env`。
- **注意**：真实 smoke 只发匿名样例；不要把真实简历/JD 写进脚本。

---

## 5. 关键文件与命令

### 关键文件

```text
backend/app/api/routes.py              所有 HTTP 路由
backend/app/services/                 业务逻辑
backend/app/integrations/dify.py      Dify 客户端/映射/Mock
backend/app/tasks/worker.py           异步任务 Worker
backend/app/models/entities.py        数据库模型
frontend/src/pages/Applications.vue   投递/求职信/面试准备
frontend/src/pages/Batch.vue          FUT-14
frontend/src/pages/Admin.vue          FUT-15
infra/dify/                           Dify 资产
HANDOFF-V1.5.md                       本文件
```

### 验证命令

```powershell
# 后端
cd backend
uv run pytest -q

# 前端
cd ..\frontend
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run
node node_modules/vite/bin/vite.js build

# E2E：默认关闭 Dify，验证 fallback
cd ..\backend
uv run python ../e2e/run_e2e.py

# E2E：真实 Dify（读取根 .env）
$env:E2E_REAL_DIFY="1"
uv run python ../e2e/run_e2e.py
Remove-Item Env:E2E_REAL_DIFY

# Dify 内容 workflow 手动 smoke
uv run python smoke_dify_v15.py
```

### 启动开发服务

```powershell
# 终端 1：API
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 终端 2：Worker
cd backend
uv run python -m app.tasks.worker

# 终端 3：前端
cd frontend
pnpm dev
```

---

## 6. 下一步建议（按优先级）

1. **Dify 收口**
   - 确认 cover/interview/profile 已发布版本与仓库一致。
   - 导入并发布 `content_audit_v1`，配置 `DIFY_CONTENT_AUDIT_*`。
   - 跑 eval（2 正/3 反），重新导出覆盖手写 DSL。
2. **真实 A6 smoke**
   - 验证 `passed/warning/blocked`；blocked 时必须回退确定性模板。
3. **发布**
   - push 后确认 CI（pytest/compileall/迁移/PG/前端/E2E）。
4. **P1 收口（按需要）**
   - FUT-14 任务化/分页；
   - FUT-11 PDF/DOCX；
   - FUT-12 练习记录；
   - FUT-15 备份执行；
   - A8 摘要。

---

## 7. 需要用户完成

1. 在本地 Dify 确认/导入并发布四套 workflow：
   - `infra/dify/workflows/career-studio-cover-v1.yml`
   - `career-studio-interview-v1.yml`
   - `career-studio-profile-v1.yml`
   - `career-studio-content-audit-v1.yml`
2. 用 `infra/dify/workflows/eval/*.json` 跑评估；发布后重新导出覆盖。
3. 在 `.env` 配置（不要提交）：
   ```text
   DIFY_COVER_API_KEY / VERSION / PUBLISHED / EVALUATED
   DIFY_INTERVIEW_API_KEY / VERSION / PUBLISHED / EVALUATED
   DIFY_PROFILE_API_KEY / VERSION / PUBLISHED / EVALUATED
   DIFY_CONTENT_AUDIT_API_KEY / VERSION / PUBLISHED / EVALUATED
   ```
4. 重启后端/Worker；设置页确认 7 套 workflow 状态与连接测试。
5. 首次 push 并确认 CI。
6. 验收：
   - `/applications` 面试准备标注；
   - `/batch` 排序/成本提示；
   - 求职信/面试准备/资料补全真实 Dify 生成；
   - A6 blocked 回退。
7. 决定是否继续 P1 项。

---

## 8. 风险

- A6 未配置时，AI 内容没有独立审计；生产前必须配置并验证。
- 手写 DSL 与已发布版本可能漂移，需重新导出。
- 批量匹配仍是同步逐条，数据量大时请求时间会上升。
- `practice_status` 只存在 questions JSON，无独立历史；统计需另加字段/查询。
- 真实 Dify smoke 只覆盖匿名样例；真实简历/JD 的数据边界仍需按产品确认。
- 本轮未提交任何密钥；`.env` 仅由用户本地维护。
