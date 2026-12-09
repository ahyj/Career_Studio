# 开发日志

## Step 0–2

- 状态：实现中。
- 决策：从空仓库建立 FastAPI/Vue 骨架；MVP 本地 owner；SQLite WAL；confirmed 版本不可变。
- 遗留：需要安装依赖后运行完整测试和前端构建。

## Step 3

- 状态：完成。
- 做了什么：补充岗位/简历列表、草稿岗位更新、匹配报告历史接口；报告返回要求文本和可定位证据；新增岗位与匹配页面；简历页支持通过条目 ID 定位证据。
- 决策：匹配仍只读取已确认版本；报告追加保存；unknown 保持独立状态，不作为零分；前端不调用 AI。
- 测试结果：后端 `pytest -q` 为 8 passed；Vite 构建通过；直接 `tsc --noEmit` 在补充 Vue 模块声明前失败，补充后需重跑。
- 遗留：真实浏览器 E2E 尚未运行；Step 4 仍待开始。

## Step 4 后端基础

- 状态：后端契约、守卫、审计与账本已实现；Step 4 整体仍未完成。
- 做了什么：A0 快照拒绝未选/隐藏条目并标明联系方式与原文件排除项；建议使用严格 Schema；加入引用白名单、数字/日期确定性检查、独立 `fact_audit_v1` 审计步骤与 fail-closed 状态；记录运行/步骤版本、耗时、错误码和哈希；阻止重复应用及跨源版本应用。
- 决策：当前只运行 Mock producer 与确定性 A6 边界，不调用真实 Dify；语义审计接入仍需 Dify 客户端完成。
- 测试结果：隔离 SQLite 下 `pytest -q` 为 8 passed；`git diff --check` 通过。
- 遗留：Worker 异步任务编排、真实 Dify client、完整事实实体守卫、前端运行账本/建议审核及 Mock E2E 未完成；不满足进入 Step 5 的门禁。

## Step 4 继续：AI 闭环

- 状态：Step 4 后端和建议审核界面已补齐；真实 Dify smoke、E2E 和测试按本次指令未运行。
- 做了什么：增加 Dify-only 客户端配置与发布/评估门禁；增加 MockDifyClient；A0 支持条目/岗位匹配上下文、联系方式脱敏、范围哈希、TTL 和一次性消费；AI 运行改为 queued Worker 任务，支持幂等、取消、重试和步骤账本；严格 WF-04/A6 Schema、证据/字段/数字/日期/岗位要求白名单守卫；建议审核页面支持范围预览、发送确认、运行账本、逐条接受/拒绝和应用新草稿。
- 决策：生产默认 `AI_PROVIDER=dify`；Mock 只在显式 `AI_PROVIDER=mock` 或旧演示入口使用；Dify 未配置/未发布/未评估时 fail-closed，不阻塞规则匹配、手动编辑和 PDF。
- 静态验证：Python `compileall`、TypeScript `tsc --noEmit`、Vite build、`git diff --check` 通过；未运行 pytest 或真实 Dify。
- 遗留：建议“修改”界面仍需补文本编辑控件；运行任务需要实际启动 Worker；迁移 `0006_ai_contract` 尚未在现有开发库执行。

## Step 4 收尾

- 状态：界面遗留已补；完整验收仍待迁移、Worker、Mock E2E 和真实 Dify smoke 验证。
- 做了什么：建议审核页增加修改文本提交、证据条目展示；新增事实必须由用户单独勾选确认后才能接受或修改；明确显示已接受/修改/拒绝状态。
- 决策：拒绝新增事实不需要确认；确认只表示用户核实事实，不改变审计阻断规则。
- 验证结果：前端 `tsc --noEmit` 与 Vite build 通过；`git diff --check` 通过。按用户此前要求未运行测试；迁移验证因 `uv` 需要下载依赖而中止，未操作开发库。
- 遗留：Worker 尚未针对明确的隔离数据库运行；Mock E2E、真实 Dify 手动 smoke 及 Step 4 测试仍未完成；不进入 Step 5。

## Step 4 验证收尾（2026-10-23）

- 状态：Step 4 代码与本地验收完成；真实 Dify smoke 因本地没有 `DIFY_*` 配置未执行，不宣称真实 Dify 门禁通过。
- 验证结果：隔离 SQLite `pytest -q backend/tests/test_api.py` 为 `10 passed`；前端 `tsc --noEmit` 通过；Vite production build 通过；Python `compileall` 通过；`git diff --check` 通过；空 SQLite 执行 `upgrade head → downgrade 0005 → upgrade head` 成功。
- 迁移说明：`0006_ai_contract` 为 SQLite batch 兼容，新增任务关联字段未建立数据库外键，应用层继续执行归属和引用校验。
- 遗留：真实 Dify smoke 需补充已发布且已评估的本地 Dify 配置；不进入 Step 5。

## Phase 0：Step 1–4 基线与仓库治理（2026-10-23）

- 状态：完成（本地 develop，未 push）。
- 做了什么：把工作树中 Step 2–4 的改动拆成 4 个功能提交（Step 2 简历页、Step 3 岗位/匹配、Step 4 后端、Step 4 前端+Dify 资产），另加 1 个仓库治理提交（docs 入库、忽略 `*.db-wal/*.db-shm` 与 `frontend/.vite`、移除已跟踪 WAL、注释语言要求）。
- 决策：按用户要求不改写历史；Step 0–2 主体已在早期提交 `acc4187`；共享文件（routes/entities/tests/main.ts）按 Step 拆中间态，最终 HEAD 与拆分前一致（备份 zip + sha256 校验）。
- 未验证：未 push；真实 Dify 未接入。

## P1-1：可复现迁移基线与测试库隔离（2026-10-23）

- 状态：代码完成，Lead 验证通过；待独立 verifier/reviewer 复核后提交。
- 做了什么：0001 重写为显式 7 表基线（不含 0002–0006 新增表/列）；新增 `backend/tests/conftest.py` 使用会话级临时 SQLite 并执行 `alembic upgrade head`；`main.py` 移除 `create_all`，Alembic 成为唯一建表路径；`alembic.ini` 增加 `prepend_sys_path = .`；README 写明先迁移再启动。
- 决策：预发布期迁移基线重写（用户批准）；开发库不删除、不 downgrade，验证只用临时库；测试库会话级隔离。
- 验证：`pytest` 10 passed ×2；临时空库 `upgrade head → downgrade base → upgrade head` 成功、`current=0006`；0001 单点 schema 为 7 张业务表且无后续列，唯一约束 `storage_key`、`(resume_id, number)`；开发库与 `step4_test*.db` SHA256 未变；`compileall` 通过；补 `prepend_sys_path` 后 `uv run alembic current` 可运行。
- 发现/遗留：alembic 以系统 locale 读取 ini，非 ASCII 注释会导致解析失败，`alembic.ini` 保持 ASCII（中文说明移到 `alembic/env.py`，并加 `path_separator`/`%(here)s` 消除 cwd 依赖）；`entities.py` 中 `tasks.retry_of_id`、`ai_runs.task_id`、`ai_runs.retry_of_id` 定义为外键，但 0006 只加普通列，且开发库缺 `ai_runs.duration_ms`，记录为待修（不修改已应用 0006）；首次 `uv run` 自动同步 `.venv` 28 个包，未新增依赖、`uv.lock` 未变。
- 待加固（reviewer P2，记录不扩范围）：测试仍是会话级共享库、无逐测试清理；`/ready` 未检查数据库/迁移状态；缺专用迁移测试（`test_migrations.py`）；`conftest` 清理已加 atexit 兜底。
- 环境修复（Lead）：执行 `uv sync --extra test` 后，`uv run pytest` 使用锁定环境 pytest 9.1.1 / alembic 1.20.1（此前回退到系统 pytest 8.3.4，属可复现门禁隐患）；联网下载 pytest/httpx 等 9 个包，`uv.lock` 未变。锁定环境复跑 10 passed ×2，迁移循环仍为 0006。
- 独立验证（verifier）：6/7 PASS；唯一 FAIL 是 `docs/dev-log.md` 不在原 5 文件清单（本记录随 P1-1 一并提交）。P3（失败会话遗留临时目录）已修：conftest 把 `upgrade` 移入 `try`，升级失败也会清理；已清掉 15 个历史残留目录。
- 未验证：真实 Dify smoke（用户批准延期）。

## P1-2：简历条目保存乐观锁（2026-10-23）

- 状态：代码完成并通过独立复核（verifier PASS；reviewer 指出的 P1 状态竞态针对修复前快照，已修复并补测试），已提交。**P1-2 只修复保存丢数据与乐观锁，不宣称 Step 2 完成**（仍缺 debounce 自动保存/脏检查/离开提示/“已核对事实”勾选，留待 Step 2 收口或 Step 7）。
- 做了什么：`PUT /api/resume-versions/{vid}/items` 改为 `{revision, items[]}` 严格 Schema（多余字段 422），`VersionOut` 返回 `revision`；`save_items` 用条件 UPDATE（`revision` 匹配且 `status='draft'`）原子校验并 `revision+1`，冲突回滚并返回 409 `revision_conflict`，confirmed 返回 400；前端提交完整条目快照并回传 revision，409 重新加载不静默覆盖、confirmed 只读、姓名从 basics 回填、保存成功用响应替换本地版本；新增 `resumeSave` 纯函数 + 3 个 vitest，后端新增 2 个回归测试。
- 决策：保存采用整体替换语义，结果只取决于本次请求；revision 由服务端单调递增；冲突用 409 而非 400；条目 ID 每次重建，AI 建议/证据必须引用当前快照 ID（已知取舍，记入遗留）。
- 验证：锁定环境 `pytest` 13 passed ×2（新增 `test_save_items_rejects_concurrent_confirm` 覆盖“读到 draft 后被并发确认”的不变量）；verifier 独立契约 a–f 全 PASS（旧 revision 不覆盖、confirmed 400 且优先于 revision、多余字段 422、revision 递增、改姓名不丢项目）；前端 `tsc`/`vitest`/`build` 均 exit 0；开发库 5 个 `.db` SHA256 未变。
- 评审后修复：条件 UPDATE 增加 `status='draft'` 并在 rowcount=0 时重读状态，关闭 confirm/save TOCTOU；`revision` 加 `ge=1`；409 提示补充“本地未保存内容已丢弃”；同步 `docs/02` 错误码与 `docs/契约-S0-API`。
- 遗留/风险：未做真实并发压测（SQLite BUSY 可能表现为 500，未设 busy_timeout）；draft 条目 ID 每次保存重建（AI/证据只引用 confirmed 快照，当前不受影响，但文档要求“条目 ID 在版本内稳定”，记为待修）；前端 409/400 分支无组件级自动化测试；保存中再次输入可能被静默丢弃、confirm 未等待进行中的保存（Step 2 交互收口时处理）。

## P1-3：上传安全加固（2026-10-23）

- 状态：代码完成；verifier 独立安全探针 PASS、reviewer 结论“可提交、无 P0/P1”，已按评审 P2 加固后提交。
- 做了什么：`clean_filename`（同时处理 `/`、`\` 的 basename、去控制字符、strip 首尾空白/点、限长 120 保留扩展名）；存储键改为 `uuid4().hex` 纯随机；`storage_path` 用 `resolve() + is_relative_to` 在写盘与提取读取前双重校验；PDF `%PDF-`、DOCX zip 魔数、MD UTF-8 且无 NUL；10MB 与扩展名白名单；新增 4 个测试（穿越文件名、伪造魔数/编码、超限、清洗边界）。
- 决策：存储键不含用户输入，真实路径永不返回客户端；校验失败统一 `invalid_file`；提取仍同步执行，迁 Worker 留到 Step 1 收口。
- 验证：verifier 用临时库独立复现 `..\..\evil.md` / `../../evil.md` 落盘在 STORAGE_DIR 内、storage_key 32 位 hex、伪造 PDF/DOCX/MD 均 400、正常 MD 提取成功（44/44 断言）；评审后加固：后缀改用原始 basename 先校验再截断（防超长非法后缀被截成合法后缀）、`mime_type` 以扩展名白名单为准、`storage_path` 拒绝空/点/分隔符键、测试改为断言 storage 根下无 evil.md 且拒绝时不落盘不建行；最终 **20 passed ×2**；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 遗留 P2：请求体在大小校验前已整体读入内存（缺 body 上限）；DOCX 仅魔数、未校验容器结构/宏；`mime_type` 仍取客户端头；先写盘后写 DB 可能留孤儿文件；上传核心逻辑仍在 `routes.py`（分层债务）；缺 `storage_path` 恶意 key 直测；测试断言依赖系统临时父目录不含同名文件，略脆。

## P1-4：预览 HTML 转义（2026-10-23）

- 状态：完成并提交；Lead 自检 + 独立 verifier PASS（21 passed ×2，独立 XSS 探针 28/28 + item_type 6/6）。
- 做了什么：`GET /resume-versions/{vid}/preview` 对标题、item_type、`str(data)` 统一 `html.escape(quote=True)`；保持 HTMLResponse 结构、`visible` 过滤与“draft 可预览”的既有行为；新增 draft/confirmed 双预览 XSS 回归测试。
- 决策：预览端点可被浏览器直接打开，不能依赖 iframe sandbox；`html.escape` 只是 Step 5 模板渲染前的止血，不引入 Jinja2、不改前端。
- 验证：锁定环境 `pytest` 21 passed ×2；独立探针确认原始 `<script`/`<img`/可执行片段不出现、转义实体与中文保留、`visible=false` 条目不出现；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 遗留 P2：预览未加 CSP/`nosniff`（Step 5 模板统一时补）；`str(data)` 是 Python repr 而非 JSON（展示问题，测试依赖该格式）；真实浏览器渲染/XSS 未做。

## P1-6：AI Schema 按文档对齐（2026-10-23）

- 状态：代码完成，verifier PASS（29 passed ×2、独立 Schema 探针 11/11）；待 reviewer 结论后提交。
- 决策（用户 2026-10-23 裁决）：文档优先；以 docs/03 §10.2 为正式契约，§5.4/§8.7 视为流程示意；字段名保持 `before_text/after_text/risk_level`、`severity` 留在每条 violation 内、required 差异不扩大改动。
- 做了什么：`SuggestionOut.suggestion_type` 增加 `"none"`；`AuditViolation` 增加可选 `value`（max 200）；`SuggestionQuestion.rationale` 改为可选（max 1000）；其余字段/`extra=forbid`/长度上限不变；新增 8 个纯 Schema 单测；调用方（services/ai.py、前端）无需适配。
- 验证：锁定环境 `pytest` 29 passed ×2；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 遗留/差异：§5.4 的 questions 示例用 `requirement_id`，后端 `SuggestionQuestion` 用 `item_id`（本次未动，记 P2）；§10.2 required 未含 `severity` 而后端必填（fail-closed 方向，保留）；`suggestion_type="none"` 的服务层业务处理未定义（当前按普通建议处理，是否应自动归入 no_suggestion 另开任务）；确定性实体守卫仍缺（P1-7）。

## P1-6b：AI 守卫补强（2026-10-23）

- 状态：完成并提交；verifier PASS（37 passed ×2、独立 Schema 探针 12/12、业务探针 6/6）。
- 做了什么：`suggestion_type` 改为必填（去默认 rewrite）；`AuditViolation.value`、`SuggestionQuestion.rationale` 可选但拒绝空串（min_length=1）；Mock 补 `suggestion_type`；`decide()` 对 none 只允许 rejected（`ai_none_not_acceptable`）；`apply_suggestions()` 排除 none（`ai_suggestion_not_applicable`）；`serialize_ai_run` 返回 `suggestion_type`；新增 7 个 Schema 测试 + 1 个 API 端到端用例。
- 决策：none 表示“不建议改”，必须显式拒绝，不能接受/应用，避免生成空转 draft；`suggestion_type` 不允许默认 rewrite，避免漏字段被静默当改写；错误码优先 none 而非 blocked（同为 400，语义可接受）。
- 验证：pytest 37 passed ×2；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 风险：生产 Dify workflow 必须显式输出 `suggestion_type`，可选字段不能用空串，否则整次运行 fail-closed 为 `ai_schema_error`（Dify 资产 v3 契约已按此写）；历史无类型行按 DB 默认 rewrite 处理，不享受 none 守卫。

## P1-6c：建议审核页识别 none（2026-10-23）

- 状态：完成并提交；Lead 抽检 `tsc --noEmit` / `vitest`（8 passed）/ `vite build` 均 exit 0。
- 做了什么：`Suggestions.vue` 增加类型标签（改写/新增事实/调整顺序/摘要/不建议修改），缺字段显示“未标注类型”而不猜 rewrite；`none` 只显示原文与原因、只保留“拒绝”；错误条改为 `role="alert"` 可见并翻译 `ai_none_not_acceptable` / `ai_suggestion_not_applicable`；apply 成功改绿色 notice；questions 渲染且 rationale 可缺；新增 `suggestionType.ts` 纯函数 + 5 个 vitest。
- 未验证：无浏览器截图/E2E 视觉回归；历史缺 `suggestion_type` 的行保持原接受/修改能力，若服务端实为 none 会返回 400 并显示中文提示。

## Dify 资产包与契约校正（2026-10-23）

- 状态：完成并入库（仅 `infra/dify/**`）；未调用真实 Dify/云模型，**未伪造 DSL**；真实 smoke 等用户配置后进行。
- 内容：`README.md`；`suggest_v1` / `fact_audit_v1` contract 升至 v3（`suggestion_type` 含 none、`value` 可选非空、question `rationale` 可选非空）+ prompts 1.1.0 + specs + eval（suggest 4 正/5 反、fact_audit 3 正/6 反）；新增 `jd_extract_v1`、`resume_extract_v1` 的 contract/prompt/spec/eval（契约先行，后端未接入，resume 可延期）。
- 冻结决策：task_type 按 docs/07（`extract_requirements` / `extract_resume` / `audit` / `suggest`）并保留 aliases；Dify End 节点必须输出名为 `result` 的变量；`evidence_ids` 只放简历条目 ID；严格 JSON、无工具/网络、不造事实。
- 验证：8 个 JSON 全部可解析；用 backend venv Pydantic 校验 suggest/fact_audit 合法样例与可校验反例；`git diff --check` 干净。
- 待用户：在 Dify 建 suggest/audit/jd_extract 三个应用 → 按 prompts 配置 → 用 eval 评估（正例全过、反例全阻断）→ 发布并导出 DSL 回填 `infra/dify/workflows/<name>.dsl.yml` → 本地 `.env` 配置（已忽略，不入库）→ 回传应用名/版本/published/evaluated/评估结果/DSL 状态（不发密钥）。之后跑真实 smoke，Step 4 才能关门。

## 文档 Batch A：实现状态清单与内部矛盾修正（2026-10-23）

- 状态：完成并提交（用户选择 1A/2A）。
- 做了什么：新增 `docs/08-实现状态与差异清单.md`（分域状态、29 条差异 ID、Step 0–7 门禁、冻结决策、更新方式）；审计原始表存 `docs/handoffs/2026-10-23-doc-audit-table.md`；最小修正 docs/02 前缀 `/api`、docs/03 §5.4/§8.7 对齐 §10.2、docs/06 Dify 时点、docs/01 设置页范围、文档份数口径、docs/04 进度表、docs/00 导航与阅读顺序。
- 决策：docs/01–07 保持设计目标态不重写；实现现状以 docs/08 为单一事实源；API 前缀保持 `/api`；岗位版本归属等剩余内部冲突记 Batch B。
- 验证：`git diff --check` 干净；docs/02 已无 `/api/v1`；29 个审计 ID 各出现一次；`pytest` 37 passed（文档改动不影响代码）。

## P1-5：中文匹配最终版 match_v2（2026-10-23）

- 状态：完成并提交；经 P1-5c/d/e 迭代，verifier 最终 PASS（**91 passed ×2**，matching 54 例；独立探针 27/27）。
- 最终实现：NFKC + lower + 空白折叠；概念级匹配（ASCII 词元+别名、CJK 连续片段≥2 字、单字丢弃）；限定词按概念首/尾剥离（熟练掌握/熟练/具有/会用/优秀的/较强的/良好/学历仅教育尾缀）并保留“相关经验/优先级”；CJK 按 和/与/及/或/以及 切分；2 字概念精确相等、≥3 字子串；概念级 partial 0.5（泛化 2 字 能力/经验/系统/管理/技术/工作/相关 不算）；否定按非空格窗口（前 4/后 3）判定，排除 非常/无比/未来/不同/不断/不仅/无论/无数/不久/不了，并覆盖 缺乏/欠缺/不善于/较差/不足/欠佳/较弱；`hard_status` 严格按 docs/02 §7.5（仅 hard missing→failed，partial 不改 hard）；`RULE_VERSION=match_v2`，旧报告不重算。
- 决策（用户暂离期间自主）：否定误判、空格否定、尾标点等 P1 必须闭环后才提交；要求侧修饰语 partial、年限/学历层级/连词嵌入、跨分句否定等不再扩规则引擎，统一记入 docs/02 §7.11 与 docs/08 §3.1 已知限制。
- 验证：锁定环境 `pytest` 91 passed ×2；matching 54 passed；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 遗留：跨分句否定仍有双向误差；要求侧“非常熟悉Python”vs 简历 Python 为 partial；年限/学历/语言等级/数字未结构化；连词嵌入词（参与/及时/和谐）可能拆错；`str(item.data)` 可能命中 JSON key；ALIASES/QUALIFIERS 硬编码（P04）。

## P1-6b2：none 数据链路与 AI 守卫补强（2026-10-23）

- 状态：完成并提交；verifier PASS（**94 passed ×2**；变异验证：删除 `services/ai.py` 落库 `suggestion_type` 赋值后新用例必失败；探针全 PASS；无 queued 残留）。
- 做了什么：`MockDifyClient(none_first_item=True)` 可产出 none；新增 API 用例覆盖 Dify 输出→Schema→落库→GET→decide 的完整链路（accepted 400 `ai_none_not_acceptable`）；`decide()` 把 `audit_status=="blocked"` 判断移到 none 之前（§10.3 规则 12），blocked+none accepted 返回 `ai_blocked_by_audit`；`AuditViolation.value`/`SuggestionQuestion.rationale` 空串归一化为 `None`（仍拒超长）；重试用例取消遗留 queued run；修正两处注释。
- 验证：94 passed ×2；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端/docs 改动。
- 遗留：测试仍是会话级共享临时库，新增“只建 run 不执行”的用例仍可能串扰，后续改 per-test DB/事务（P2）；空串→None 是对既有“空串即拒绝”的语义放宽，与 docs/03 §10.2 一致。

## Dify 资产空串语义同步（2026-10-23）

- 状态：完成并提交（仅 `infra/dify/**`）。
- 做了什么：README/contracts/prompts/specs/eval 统一为“`value`/`rationale` 可选；若提供语义上应为非空；后端把空串归一化为未提供（None），不整次 `ai_schema_error`；超长仍拒绝（>200/>1000）”；prompt 版本 1.1.0→1.1.1；fact_audit eval 新增空串归一化正例（4 正/6 反），suggest 4 正/5 反。
- 决策：保留 JSON Schema 的 `minLength`（仅约束“有值时”的 Dify 输出），并在 notes 说明后端容错；历史 changelog 行保留原表述作为历史。
- 验证：8 个 JSON 可解析；Pydantic 实测 `value=""→None`、`rationale=""→None`、超长拒绝；case id 唯一且满足 ≥2 正/2 反。
- 未验证：真实 Dify 需重新粘贴 1.1.1 prompt 并重跑评估；DSL 仍待回填；jd/resume 未接入后端。

## P1-7：确定性 ASCII 实体子集守卫（2026-10-23）

- 状态：完成并提交；verifier PASS（**109 passed ×2**；变异验证：删除实体守卫后单测与端到端必失败；临时库探针全 PASS）。
- 做了什么：`_guard` 增加空/纯空白 `after_text` 阻断（`ai_fact_violation`）；新增 ASCII **实体候选**启发式（含词内 `+#.`、全大写、词内大写、非句首首字母大写；普通英文小写词不作为实体）；allowed = `before_text` + `evidence_ids` 条目 data 的递归字符串，**JD 不计入**；别名 `js/ts/py/postgres` 归一；规则 7 改为按去重 `item_id` 计数；8 个新测试（空 after、英文改写不误伤、Kubernetes 阻断、嵌套 evidence 放行、别名额、规则 7 三例）+ 端到端 blocked→accept 400。
- 验证：109 passed ×2；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端/docs 改动。
- 已知限制（A6 兜底）：中文实体、句首大写新专有名词、全小写新词元可能漏检；CI 的 Mock A6 恒 `passed`，真实 A6 语义未验证；实体守卫是纵深防御，不是唯一防线。

## P1-6b3：AI 应用/可选字段/账本收口（2026-10-23）

- 状态：完成并提交；**Lead 自检 PASS**（118 passed ×2、Schema 探针符合预期、compileall、开发库未变）。原 verifier/reviewer 两次 subagent 中途失败，改由 Lead 逐行复核 5 文件 diff。
- 做了什么：`apply_suggestions()` 在通用不可应用错误前先报 `ai_blocked_by_audit`；可选 string（`requirement_id` 等）空串/纯空白归一化为 `None`，白名单判断改 `is not None`；`value`/`rationale` 纯空白→`None`；`SuggestionQuestion` 按 §5.4 补可选 `requirement_id`；`cancel_run` 对 queued 运行写 `finished_at` 与 `duration_ms`；`tests/conftest.py` autouse 清理残留 queued 运行/任务；补强断言（blocked+none 的 DB 决定、none 类型序列、rationale 1000 边界）；修正两处注释。
- 验证：118 passed ×2；Schema 探针（空串/空白/非空/1000 边界）；compileall exit 0；开发库 5 个 `.db` SHA256 未变；无依赖/迁移/前端改动。
- 遗留（P2，未扩范围）：apply 同时含 blocked 与不存在 ID 时先报 blocked（未定义优先级）；`SuggestionQuestion.requirement_id` 尚未写进 `infra/dify` 契约/prompt；纯空白超长会先归一化为 None（绕过 max_length，无落库风险）；conftest 清理可能掩盖“用例忘记清理”的泄漏；`serialize_ai_run` 未返回 `requirement_id`；前端缺 `ai_blocked_by_audit` 文案映射。

## Step 5 B0 spike：PDF 技术路径（2026-10-23）

- 状态：spike 完成；尚未进入 Step 5 门禁。
- 依赖：`jinja2==3.1.6`、`playwright==1.64.1`（`uv add`，pyproject/uv.lock 已更新）。
- 浏览器：Playwright Chromium 下载在本环境网络中长时间无进展，未完成；改用系统 **Microsoft Edge 155.0.4283.62**（Chromium 内核，Playwright `channel="msedge"`），不额外下载浏览器。渲染器计划按 `bundled chromium → msedge → chrome` 顺序回退。
- spike 结果：中文 A4 简历（含工作/项目/技能、长中文 bullet）→ **1 页**、75,665 bytes；`java_script_enabled=False` 下 JS 探针文本保持 `ORIGINAL`；`http://example.com/x.png` 请求被拦截；`msyh.ttc`/`simsun.ttc` 字体存在。
- 结论：Jinja2 + Playwright（系统 Edge）路径可用；PDF 只从 confirmed 版本生成，预览复用同一模板/投影。
- 风险：系统 Edge/Chrome 升级可能改变分页；Windows 服务权限/无桌面会话启动需验证；字体嵌入未逐字验证；CSS 分页（长表格/双栏断层）需模板回归；Playwright 浏览器下载在受限网络下不可用。

## Step 5a：文档渲染数据层与 PDF 管线（2026-10-23）

- 状态：后端主体完成并提交；前端文档工作室未做（Step 5b）。
- 做了什么：迁移 0007 新增 `templates`/`template_versions`/`documents` 三表并 seed 两套内置模板（固定 UUID）；模型与 `project_resume` 共享投影（只读 confirmed，缺失模块为空）；`create_document` 校验归属/confirmed/已发布；`render.py` 用 Jinja2（自动转义、CSS `safe`）+ Playwright（JS 禁用、非 file/data 请求拦截、2MB HTML 上限、60s 超时、bundled→Edge→Chrome 回退）；Worker 新增 `document_render`；API 新增 `/templates`、`/resume-versions/{id}/documents`、`/documents`、`/documents/{id}`、`/documents/{id}/pdf`、`/resume-versions/{id}/preview.pdf`。
- 验证：`pytest` **129 passed**（documents 6 + render 5 新增）；迁移 `0007 → 0006 → 0007` 往返成功；PDF 生成/下载 `%PDF`、页数 ≥1、ready 幂等；开发库 5 个 `.db` SHA256 未变；无新依赖（jinja2/playwright 已在前一提交）。
- 决策：预览=PDF 且不写 `documents/files`；浏览器回退 Edge/Chrome；模板 seed 固定 UUID（D-16/D-17）。
- 遗留：前端文档工作室/模板选择/历史下载；`options` 的字号/边距尚未真正生效；`page_count >2` 的提示与“参考值”未做；Worker 失败重试/取消、字体逐字嵌入验证、PDF 内容文本回归未做；部分端点暂无 response_model。

## Step 5b：文档工作室前端（2026-10-23）

- 状态：完成并提交；`tsc --noEmit` / `vitest`（8 passed）/ `vite build` 全 0；Playwright 手动冒烟通过。
- 做了什么：新增 `/documents` 路由与导航“文档”；`Documents.vue` 用 Element Plus（Select/Button/Tag/Alert/Empty/Skeleton）；模板卡片（单栏/双栏小样）；预览=PDF（同源 `preview.pdf` + `#navpanes=0&view=FitH`）；生成→1.2s 轮询→ready 提示→历史列表→下载；loading/empty/error/success/disabled 五态；窄屏响应式、键盘 focus、`prefers-reduced-motion`。
- 冒烟证据：临时库 + 临时存储 + 后端 8000 + Vite 5173，Chromium（Chrome 通道）打开 `/documents`：2 个模板、1 个确认版本、预览 1 页；点击“生成 PDF”→Worker 渲染→历史“已生成 1 页”；PDF 中文正常（张明/示例科技/技能标签），无 JS/网络错误（仅 favicon 404）。
- 决策：iframe 直接指向同源预览 API，不用 blob URL——blob iframe 在部分 Chromium/headless 环境中会空白；PDF 交给浏览器内置阅读器。
- 遗留：无组件单测（Step 7 e2e 补）；系统 Edge headless 下 PDF 阅读器空白（Chrome/正常浏览器正常，需在目标浏览器复验）；`options` 未生效；历史只显示模板 ID 前缀；>2 页提示未做。

## Step 6：投递记录与状态历史（2026-10-23）

- 状态：完成并提交；backend `pytest` **134 passed**（applications 新增 5）；frontend `tsc`/`vitest`（8）/`build` 全 0；Chrome 手动冒烟通过。
- 做了什么：迁移 0008 新建 `applications`/`application_events`；模型；服务校验“岗位版本已确认、简历版本已确认、PDF ready 且属于同一简历版本”，状态机正向可跳级、不可回退、拒绝/主动终止可从任意未终结状态进入，事件只追加；API `POST/GET /applications`、`GET /applications/{id}`、`POST /applications/{id}/status`；前端 `/applications` 投递台（状态流水线计数、新建投递、状态更新、历史时间线、五态、响应式）。
- 决策：`job_version` 必须 confirmed（投递固定引用已审核 JD）；PDF 可选，缺省显示“待补材料”；状态用英文码 + 中文标签；看板以“状态 chip 过滤 + 列表”代替拖拽看板，避免 MVP 引入拖拽依赖。
- 验证：134 passed；迁移 0008 随 conftest 全量升级通过；临时库 + 临时存储 + 后端 8000 + Vite 5173 冒烟：2 条投递、9 个状态 chip、历史展开正常、无 JS 错误（仅 favicon 404）。
- 遗留：无自动化 E2E（Step 7 补）；无备注/渠道编辑、详情抽屉、拖拽看板；PDF 关联需先有 ready 文档；统计/导出按 V1.5。

## Step 7（部分）：工作台、设置/关于、CI、演示数据、README（2026-10-23）

- 状态：部分完成并提交；backend `pytest` **136 passed**（overview 新增 2）；frontend `tsc`/`vitest`（8）/`build` 全 0；Chrome 冒烟工作台/设置两页通过。
- 做了什么：新增只读聚合 `GET /api/overview`（计数/状态/最近投递/下一步）与 `GET /api/meta`（Dify 配置是否就绪、隐私边界、版本；不下发密钥）；工作台重做为“关键数据 + 下一步 + 最近投递”；新增设置/关于页（只读 AI 状态、隐私、技术栈）；导航补齐 7 项；CI 增加前端 `tsc`/`vitest`；`backend/scripts/seed_demo.py` 演示数据；README 重写（启动/测试/Dify/缺口）。
- 决策：设置页只读，不提供密钥编辑/多 Provider；PDF 浏览器用例在非 Windows CI 整模块 skip（Linux 无 Edge/Chrome）；工作台只做引导，不做报表。
- 验证：136 passed；seed 脚本在临时库跑通（简历/岗位/匹配 ID 输出）；Chrome 冒烟工作台/设置无 JS 错误。
- 遗留：5 条 Step 7 e2e、上传/资料库 UI、任务抽屉、编辑器自动保存/“已核对事实”勾选、release 清单与离线演示；CI 未跑 e2e。

## Step 7 收口：资料库、E2E、编辑器核对与发布清单（2026-10-23）

- 状态：完成并提交；backend `pytest` **139 passed**；frontend `tsc`/`vitest`（8）/`build` 全 0；**E2E 5/5 PASS**（Chrome）。
- 做了什么：`GET /api/files` + 资料库页（上传 md/docx/pdf、提取状态、查看文本，正文不进列表响应）；简历页 900ms 自动保存草稿 + 确认前必须勾选“我已核对条目中的事实”；文档工作室 >2 页提示 + 长内容真实分页测试；`e2e/run_e2e.py` 五条流程（工作台/资料库/文档/投递/设置，临时库+临时存储+自动起停服务）；`docs/09-验收与发布清单.md`（环境/检查/门禁/红线/发布/回滚/外部阻塞）。
- 决策：E2E 用独立临时库与端口，不碰开发库；CI 不跑 E2E（Linux 无浏览器），发布前本机手动跑；PDF >2 页只提示不阻断（docs/02 §11.4）。
- 验证：139 passed；E2E `ALL PASS: 5/5`；前端构建通过。
- 遗留：任务抽屉、PDF options（字号/边距）生效、CI E2E、真实 Dify smoke；Step 4 仍不能关门。

## Step 5 补充：版式 options、页数提示与长内容分页（2026-10-23）

- 状态：完成并提交；backend `pytest` **140 passed**；frontend `tsc`/`vitest`/`build` 全绿；E2E 5/5 PASS。
- 做了什么：`render_html/html_to_pdf/render_document/render_preview` 支持 `options`（`font_size` 9–13pt、`margin_mm` 10–24，非法值回落默认）；预览接口支持 `font_size` 查询参数并叠加到模板；文档工作室增加字号选择（紧凑/标准/宽松），生成时写入 `documents.options`；`>2 页` 显示提示且不阻断；新增长内容分页测试（45 条 bullet ≥2 页）与字号 options 测试。
- 决策：options 只覆盖正文字号/页边距，不改模板结构；非法值静默回落而不是 400，保证渲染任务稳定；页数超限只提示不阻断（docs/02 §11.4）。
- 验证：140 passed；E2E 5/5；预览/正式 PDF 使用同一 options 路径。
- 遗留：主题色/模块顺序 options 未做；任务抽屉、CI E2E、真实 Dify 仍未完成。

## CI/交付补充：E2E 进入 CI、Playwright Chromium 回退（2026-10-23）

- CI 增加 e2e job：安装后端/前端依赖 + `playwright install --with-deps chromium`，执行 `e2e/run_e2e.py`；E2E 脚本浏览器顺序改为 Chrome → Edge → bundled Chromium，Linux 无系统浏览器时用 CI 预装的 Chromium。
- 验证：本机 E2E 仍 5/5（Chrome）；CI 配置未在本机实跑（需 push 触发，用户未授权 push）。
- 遗留：任务抽屉、真实 Dify；CI E2E 首次运行结果需用户 push 后在 GitHub 确认。

## Step 7 补充：任务抽屉（2026-10-23）

- 状态：完成并提交；backend `pytest` **141 passed**；frontend `tsc`/`vitest`/`build` 全绿；E2E 5/5。
- 做了什么：`GET /api/tasks?limit=` 返回最近任务（kind/status/attempt/error_code，不返回正文）；资料库页增加“任务记录”抽屉，展示上传提取/AI/PDF 任务状态；上传后自动刷新任务列表；新增 3 个文件/任务测试。
- 决策：任务列表只给元数据，正文仍走文件提取接口；任务失败不阻断资料库主流程。
- 验证：141 passed；E2E 5/5；列表响应无 text 字段（测试断言）。
- 遗留：真实 Dify smoke（外部）；CI E2E 需 push 后确认。

## Step 2 补充：简历预览页数（2026-10-23）

- 状态：完成并提交；frontend `tsc`/`vitest`/`build` 全绿；backend 未改（141 passed）。
- 做了什么：简历页在 confirmed 版本上调用 `preview.pdf` 读取 `X-Page-Count`，显示“约 N 页”；草稿显示“确认后可查看页数”；HTML 预览保持不变，不写 documents。
- 决策：页数来自真实 PDF 渲染，不做前端估算；确认前不渲染 PDF，避免把草稿当正式输出。
- 遗留：脏检查/离开提示、编辑器拖拽排序仍未做（Step 2 质量项，不阻塞主门禁）。

## Dify 配置加载与 DSL 回填（2026-10-23）

- 收到用户导出的 `career-studio-suggest-v1.yml`（WF-04）与 `career-studio-jd-extract-v1.yml`（WF-02），已提交 `8c6a6e1`；本地 YAML 解析通过，Start 输入与 End `result` 后端契约一致。
- 后端 `Settings` 现在会读取 `backend/.env` / 仓库根 `.env`（`override=False`，不覆盖 shell/测试变量）；显式加入 `python-dotenv` 依赖；`.env.example` 补齐 DIFY_BASE_URL/SUGGEST_*/AUDIT_* 占位。
- 仍未执行真实 smoke：缺 A6 `fact_audit_v1` DSL/API Key；WF-04 一次运行会调用 A6，缺配置会 fail-closed。WF-02 后端尚未接入，不需要 key 也能跑主流程。
- 2026-10-23 补充：用户提供 WF-02 Key 并创建根 `.env`，已写入 `DIFY_JD_EXTRACT_*`（版本占位 `jd_extract_v1@2026-10-23`、published/evaluated=false）；`DifyClient` 先登记 `jd_extract_v1` 映射，但无调用方。`DIFY_BASE_URL`、WF-04 Key、A6 Key 仍为空，尚未 smoke。
- 2026-10-23 补充：用户导出 A6 `career-studio-fact-audit-v1.yml`，本地解析通过（Start `snapshot/suggestion/source/instruction`，End `result`），已提交；但 `.env` 中 `DIFY_BASE_URL`、`DIFY_SUGGEST_API_KEY`、`DIFY_AUDIT_API_KEY` 仍为空，真实 smoke 仍无法开始。
- 2026-10-23 补充：新增 `backend/scripts/dify_smoke.py`（临时库、真实 Dify、suggest→A6→decide→apply，失败码清晰）；dry-run 确认当前缺少 9 项配置，未执行真实调用。

## Step 4 真实 Dify smoke（本地，2026-10-23）

- 环境：本地 Dify `http://localhost/v1`；WF-04 `suggest_v1@2026-10-23`、A6 `audit_v1@2026-10-23`；Key 只在本地 `.env`，未入库/未打印。
- 关键适配：Dify 0.7 的 Start 变量没有数组类型，`items`/`source` 只能声明为 json_object；`DifyClient._adapt_inputs` 在 HTTP 边界把数组包成 `{"items":[...]}`、把 A6 的 instruction 包成 `{"text":...}`，并省略 None 可选字段；后端内部/Mock/契约仍用数组。新增 3 个传输层测试。
- 真实结果（`uv run python scripts/dify_smoke.py`，临时库，两次）：
  - run `3ed40f12...`：`succeeded`，suggestions=1（none）、A6 passed，按规则拒绝 none，不生成 draft；suggest 4267ms、audit 1189ms。
  - run `93a40c48...`：`succeeded`，suggestions=2（none+rewrite）、A6 passed 1/blocked 1；接受 rewrite，apply 生成新 draft `7f5cd425...`；suggest 5716ms、audit 1697ms。
- 验证：`pytest` 144 passed；两次 smoke run/step 均 succeeded；输出无 Key/正文；临时库自动清理。
- 遗留：WF-02 尚未接后端；账本字段（AI03）仍缺；云端 Dify 未复验；模型可能全部返回 none（链路通过 ≠ 建议质量）。

## WF-02 接入与 AI03 账本（2026-10-23）

- WF-02：新增严格 Schema（category/weight/source_quote/confidence/needs_review）+ 服务 + `POST /api/job-versions/{id}/extract-requirements`；只返回候选、不落库；Jobs 页“AI 提取要求”追加候选供审核。真实本地 Dify smoke 通过：2 条要求、source_quote 全部可回指 JD。
- AI03：迁移 0009 增加 `model/prompt_set_version/input_hash/tokens/engine_run_id/decided_at`；DifyClient 记录 `total_tokens/workflow_run_id`；run_ai 汇总写入、decide 写决定时间；API/审核页展示。迁移 0009↔0008 往返通过。
- 真实 WF-04+A6 账本证据：`tokens=6049`、`engine_run_id=c362aca7...`、`input_hash=47ed03ce...`、`prompt_set_version=suggest_v1@2026-10-23`；本轮 A6 全阻断，按 fail-closed 拒绝。
- 验证：`pytest` **150 passed**；前端 tsc/vitest/build 全绿；两个独立 subagent（评审/真实 smoke）都在返回前失败，未形成第三方报告。
- 安全：`.env.example` 曾在 `75b6f8a` 带入 suggest Key（未 push），已在 `f876127` 清空；建议轮换。

## V1.1 准备：侧栏固定 + PostgreSQL 迁移 + 清理（2026-10-27）

- 侧栏：`App.vue` 拆分滚动容器；桌面主内容滚动时 aside 固定；窄屏回块布局；tsc/build 通过，headless 实测 aside top 不变。
- PostgreSQL：根 `.env` 切到本机 PostgreSQL 18（库 `career_studio`）；新增 psycopg 依赖、Alembic 读 `DATABASE_URL`、`0007` boolean 默认值改 `sa.false()`；新增 `scripts/migrate_sqlite_to_postgres.py`（dry-run/备份/FK 顺序/自引用拓扑/逐表校验/脱敏）。
- 实际迁移：停 API 后 `alembic upgrade head` + 迁移脚本；22 张表、516 行、21 张业务表逐表一致；`resumes=73/jobs=19/matches=27/files=18/ai_runs=4`；模板保留 seed 行。
- 切 PG 重启后：`/health`、`/api/overview`、`/api/jobs`、`/api/resumes`、`/api/files`、`/api/documents`、`/api/applications`、`/api/meta` 均 200；Vite 代理同样 200。
- 清理：旧根 SQLite、step4 调试库、根 storage、4 个孤儿上传文件、pytest/Vite 缓存、`frontend/dist`、`__pycache__` 已删；当前开发库与 18 个被引用上传保留；保留一份迁移前 SQLite 备份。
- 验证：pytest 150 passed；前端 tsc/build 通过；源 SQLite 未删除/未改。
- 遗留：`index.html` viewport meta；源库 `ai_runs.duration_ms` 历史漂移（迁移写 NULL）。

## V1.1 批次 A：认证/会话/角色与数据隔离（2026-10-27）

- 新增迁移 0010：`users`/`sessions`；Argon2 密码哈希（pwdlib），Cookie token 只存 SHA-256；admin 固定 id=local-owner 承接 MVP 数据。
- 新增 `/api/auth/register|login|logout|me|change-password`；Cookie HttpOnly/SameSite=Lax/7 天；登录失败按 username+client 限流（5 次/60 秒）。
- 所有业务路由改为 `owner = Depends(current_owner)`，owner 只来自会话；admin 也不能跨 owner 查询。旧 150 用例通过 `AUTH_DISABLED=true` 保持 local-owner fixture，认证自身由 test_auth 覆盖。
- 前端新增 `/login`、`/register`、路由守卫、侧栏账号/退出、设置页修改密码；AuthShell 使用 Element Plus 与 frontend-design 约束。
- 初始 admin 由 `scripts/init_admin.py` 从根 `.env` `INITIAL_ADMIN_PASSWORD` 创建，不打印密码；登录后改密即可。
- 验证：pytest **152 passed**；vitest **11 passed**；tsc/build 通过；Edge 实测未登录跳登录、admin 登录/退出、旧 73 简历可见。
- 未提交：本批次改动待与 docs 一并提交。

## V1.1 批次 B：岗位版本历史 + 多岗位对比（2026-10-27）

- FUT-03：`job_versions` 服务 + `GET/POST /api/jobs/{id}/versions`、`GET /api/job-versions/{vid}/diff/{other}`；显式新建 draft（同 job 仅一个 draft），复制 JD/要求；Jobs 页版本历史/新建/上一版 diff。
- FUT-04：`GET /api/matches/compare`（2–3 只读）、`GET /api/resume-versions/{vid}/diff/{other}`、`GET /api/matches/{mid}/export.md`；新增 `/compare` 页面（指标表、逐条状态对齐、Markdown 导出、简历 diff），导航“岗位对比”。
- 无新表/迁移；所有新路由带会话 owner；旧匹配/投递引用不漂移。
- 验证：pytest **163 passed**；前端 tsc/vitest（21）/build 通过；PG 登录后版本/对比/导出 API 200；Edge 对比 2 份报告指标表 7 行。
- 限制：AI 对比摘要未接新 workflow；报告导出仅 Markdown；岗位 diff 以 category+text 为键，简历 diff 对跨版本 id 做 item_type+position 配对。

## V1.1 批次 C：通知、回收站、导出与注销（2026-10-27）

- 0011 notifications + Worker 终态通知；0012 软删除 `resumes/jobs/files.deleted_at`；GET/read/read-all 通知 API；回收站 list/restore/purge（7天过期由 Worker 每60秒清理，被投递/文档引用拒绝）。
- `GET /api/account/export` ZIP（JSON + 文件，不加密、不含密钥/内部路径）；`DELETE /api/account` 密码 + “注销账号”确认，整体事务删除业务数据/文件/会话/账号。
- 前端新增 `/notifications`、`/recycle`、侧栏两项与未读角标；Settings 数据与账号面板；Resumes/Jobs/Library 增加删除入口。
- 验证：pytest **183 passed**；前端 vitest 26/tsc/build 通过；PG 通知/回收站/导出/软删/purge 冒烟；Edge 三页加载无错误。
- 限制：注销未在真实 admin 数据执行；导出同步；通知仅站内；导航位置与 docs/01 建议不一致，待文档统一。

## V1.1 批次 D：OCR、Dify 只读设置、PDF 版式（2026-10-27）

- OCR：安装 `rapidocr`/`onnxruntime`/`pymupdf`；0013 给 file_texts 加 kind/warnings；图片上传自动 OCR、扫描 PDF 逐页栅格化；Worker `ocr` 写文本+低置信度；`POST /files/{id}/ocr`、`GET text?kind=ocr`；资料库增加 OCR 操作/提示。合成图片与合成扫描 PDF 实跑成功；真实简历样本待用户放 `samples/ocr/`。
- Dify：按用户决定只读环境变量配置；`/api/meta.ai` 增加 source/env_only/base_url_host/workflow_mapping，不下发密钥；设置页展示，未做 PATCH。
- PDF：字体白名单（雅黑/宋体/楷体）、行高、字号、页边距；预览与生成共用；真实 preview.pdf 200/1页；第三套模板暂不做。
- 验证：pytest **188 passed**；前端 tsc/vitest 26/build 通过；PG `0013`；Edge 资料库/设置/文档页无错误。
- 待办：用户提供真实中文简历 OCR 样本并做校正验收；云端 Dify 复验；PDF 字体逐字回归/第三模板可选。
- E2E 已适配 V1.1 认证：临时库注册 e2e-admin 并登录后跑 5 条流程，`ALL PASS: 5/5`。

## V1.1 增强：严格回收站、第三模板、AI 摘要、OCR 验收（2026-10-27）

- 回收站版本级严格拦截：父简历/岗位软删除后 preview/items/confirm/restore/documents/diff/AI/匹配等统一 404；恢复可用；新增 strict 测试。
- 第三模板 0014“技术紧凑版”（compact，固定 UUID），API 3 套、迁移 3→2→3、真实 PDF 1–2 页测试通过；PG 已到 0014。
- AI 对比摘要：Dify compare_v1 DSL/prompt/spec/contract/eval 资产；后端 `/matches/compare-summary` + `DIFY_COMPARE_*` + Mock；前端按钮/展示；用户已配置本地 Dify，真实 2 份匹配 smoke 通过。
- OCR 仅支持 PDF（用户决定）：关闭图片上传；三份 PDF 验收通过，阈值/模式告警 + 校正保存。
- 验证：pytest **199 passed**；前端 tsc/vitest 26/build 通过；E2E 5/5（隔离 8010/5180 端口）。
- 遗留：admin 登录冒烟与 `.env` 初始密码不一致，未擅自重置；首次 push/CI 未做。

## 简历能力增强：6 套模板 / 结构化编辑器 / DOCX 导出（2026-11-01）

- 授权：用户 2026-11-01 选择「B. 完整：功能模块 + 预览 + 模板 6 套 + 照片 + 模块排序/标题配色 + DOCX 导出」；契约 `docs/handoffs/2026-11-01-resume-enhancement-contract.md`；参考 `D:\resume-builder` 的版式与交互思路（不复制其代码结构）。模板 6 套属按用户指令提前实现 `docs/05` 的 `FUT-09`/`FUT-18`。
- 后端：`project_resume` 扩展 `honors`/`layout`/`photo`；新增 `honor`/`layout` 两种 `item_type`；`layout` 白名单兜底（顺序/小标题/配色/分隔线），`allow_draft` 只给 HTML 预览，PDF/DOCX 仍只接受 confirmed。
- 模板：`0018_resume_templates` 为 3 套旧模板各加 v2、并插入现代简约/优雅知性/开放两栏 3 套新模板；旧 v1 内容零改动；`list_published_templates` 改为每套模板只返回最新发布版本（接口仍 6 条，旧版本留给历史文档复现）。模板只用系统字体、无脚本/外链/外部字体，版式经 body CSS 变量（`--accent`/`--line`/`--line-width`）承接。
- 预览：`GET /resume-versions/{vid}/preview` 改为返回模板 HTML（draft 可预览，只读投影不落库）；`preview.pdf` 保持只接受 confirmed；文档工作室预览仍为 PDF。
- DOCX：新增 `resume_docx.py` + `GET /resume-versions/{vid}/docx`，通用单栏（姓名/意向/联系方式/照片 + 按 `layout.section_order` 的模块），微软雅黑并设 `w:eastAsia`、A4 16mm；明确不复刻 6 套版式。
- 前端：`/resumes` 改为结构化表单 + 照片（压缩到长边 420px、JPEG 0.85，data URL 内联）+ 版式设置（模块顺序/小标题/标题色/分隔线）+ A4 模板 HTML 实时预览；`/documents` 6 张模板卡片、页边距 10–24mm、导出 Word；新增纯逻辑层 `resumeEditor.ts`/`documentStudio.ts` 及 spec。
- 决策：不新增依赖（复用 `python-docx`）；`layout` 作为版本条目随 `items` 整体替换提交，不另建接口；预览不落库；不因支持 draft 预览放宽 PDF/DOCX 闸门。
- 测试与验证：pytest **295 passed / 0 failed**（本机 `.env` 配了 A6-CONTENT 曾让 `test_content_audit_unconfigured_is_unavailable` 失败，已由 conftest 清空 `DIFY_CONTENT_AUDIT_*` 修复）；前端 vitest **11 files / 100 tests**、`vite build` 通过（Resumes chunk 56.14 kB / gzip 18.20 kB）；E2E **5/5**（channel=chrome，AI 关闭）；迁移 0018 往返 6/9 → 3/3 → 6/9，PG 开发库已到 0018；视觉 QA 6 套版式结构互不相同。
- 卡点：`test_documents.py`/`test_template_compact.py` 原按 3 套模板断言，需同步为「6 套 + 每套取最新版」；`documents.options` 的 `margin_mm` 在预览/生成两处必须同名同值（前端统一走 `studioOptions()`）；照片接近 800,000 字符时 HTML 会逼近 2MB 上限，可能 400 `document_too_large`。
- 遗留：DOCX 未做 Word/WPS 人工视觉验收；旧 v1 模板不渲染照片/荣誉；真实 Dify（含 A6-CONTENT）未跑，E2E 只在 AI 关闭时通过；像素级字体回归未做。
- 文档：同步 `docs/01`、`02`、`05`、`07`、`08`、`09` 与本文件，并新增交接 `docs/handoffs/2026-11-01-resume-enhancement.md`。

## 简历工作台 v2：页面合并 / 字段模块化 / 实时预览（2026-11-01 第二轮）

- 授权：用户 2026-11-01 第二轮反馈 6 条（侧栏「文档」并入简历页、新建前选模板、版本/确认区放最底部、版式改模块拖拽并删小标题/配色/分隔线、基础信息字段模块化、实时预览无延迟不闪烁）；唯一契约 `docs/handoffs/2026-11-01-resume-workspace-v2-contract.md`。
- 页面：`/documents` 页面删除（`main.ts` 保留 `redirect: '/resumes'`），`Documents.vue` 移除；简历页改为工作台——空态三步提示 + 先选模板再创建；编辑态左「基础信息 + 模块卡片」右「`LivePreview` + `DocumentPanel`」；底部「版本与确认」（版本选择/历史恢复/核对勾选/确认/删除）。顶部不再出现版本、确认与删除。
- 数据：`basics.data` 增加 `fields{show,label}` 与 `age`/`years`，编辑器不再写 `summary`/`photo_shape`；`layout.data` 只写 `section_order`（只含已添加模块）与 `template_version_id`，`section_titles`/`title_color`/`line_color`/`line_width`/`show_lines` 不再由前端写入（服务端继续给默认值兼容旧数据）。
- 后端：`documents.py` 抽出 `project_items(items)`，`project_resume(..., items=None)` 支持条目覆盖；新增 `_field_flags`/`_project_basics`（contact 顺序 phone→email→city→years→age，title 不参与 contact；title 隐藏时把 contact 挪进 title、contact 置空，避免模板副标题出现孤立「 · 」）；新增 `POST /api/resume-versions/{vid}/preview-html`（`PreviewRenderIn`：`items` 1–200 条、`extra=forbid`，不写库、不涨 revision，draft 可渲染；HTML 超 2MB → 400 `document_too_large`）。
- 前端：新增 `TemplatePicker.vue`（6 张版式缩略卡）、`LivePreview.vue`（`DOMParser` 取 `<style>`/`<body>` 写入 shadow root，A4 794px 按容器 `scale()`，120ms 防抖 + 序号丢弃过期响应，失败保留旧内容）、`DocumentPanel.vue`（模板切换/版式微调/生成下载 PDF/导出 Word/历史）；`resumeEditor.ts` 增加字段增删/标签开关、`section_order` 增删/上下移/拖拽重排与照片固定方形；`resumeSave.ts` 保存前去掉旧 `photo_shape`；`documentStudio.ts` 增加 `previewRenderUrl`/`previewBody`/`PREVIEW_HTML_DEBOUNCE_MS=120`。
- 决策：不新增依赖（原生 HTML5 DnD，不引拖拽库）；不新增模板版本（复用 6 套）、不改迁移；实时预览走服务端渲染以保持与 PDF 同一投影；`preview-html` 只读，不放宽 PDF/DOCX 的 confirmed 闸门；`layout` 仍随 `items` 整体替换提交，不另建接口。
- 测试与验证：pytest **305 passed / 0 failed**（52.67s）；前端 vitest **11 files / 121 tests**；`vite build` 通过（Resumes chunk 95.07 kB / gzip 30.91 kB）；E2E **5/5**（channel=chrome，流程「简历导出 PDF 与下载」改为在 `/resumes` 导出）；浏览器 QA：6 套模板、侧栏无「文档」、picker 6 卡、预览无 iframe、实时预览首次 3ms/修改后 189ms、模块拖拽可用（自动化 `drag_to` 不触发 HTML5 DnD，手动鼠标序列可重排；另有上移/下移按钮）、PDF 生成后历史「已生成」、390px 无横向溢出。
- 卡点：LivePreview 不能每次输入都重建 shadow root（会闪）；用 `replaceChildren` 只替换内容 + 请求序号丢弃过期响应。拖拽只用 `dragstart/dragover/drop` 时，Playwright `drag_to` 不触发 HTML5 DnD，需保留上移/下移按钮作为键盘/触屏与自动化后备。`title` 隐藏兼容必须放在投影层，改模板会让 6 套模板同时漂移。
- 遗留/限制：HTML 预览不分页（内容超过一页纸面自然延伸，分页以 PDF 为准）；预览与 PDF 共用模板但 `@page` 边距在屏幕上不生效；生成 PDF 依赖 Worker；真实 Dify 未跑；拖拽仅桌面鼠标；`preview.pdf`/`previewUrl` 保留但导出面板不展示 PDF 预览。
- 文档：同步 `docs/01`、`02`、`05`、`07`、`08`、`09` 与本文件，并新增交接 `docs/handoffs/2026-11-01-resume-workspace-v2.md`。

## 2026-11-02 前端视觉改造（证据工作室规范）

- 范围：前端全部页面按用户提供的《Career Studio 前端设计规范》（Achromatic ledger）重做视觉；后端/API/业务逻辑不改。
- 改动：新增 `frontend/src/styles/{tokens,base,element-plus,shell}.css`（冷灰纸面、墨色主按钮、证据蓝焦点、12px 面板、禁用态对比度）；`App.vue` 改为 224px 固定侧栏 + 70px 路径栏（日期/通知）+ 线条图标 + ≤680px 顶栏/抽屉导航；工作台重做（删 KPI 行）、简历工作台、岗位/对比/建议/批量、投递看板、资料库、通知、设置、回收站、管理员、登录/注册全部统一。
- 集成修复：390px 简历编辑区与模块卡片轨道 overflow（改 `minmax(0,1fr)`）；Element 禁用按钮文字不可见（全局修）；建议审核发送前确认不再倒出整段 JSON/照片 base64（改条目摘要）。
- 决策：不新增依赖/UI 库；不引入第二套状态库；只改页面与样式，保持 E2E 钩子与仍存功能入口（登录/注册/管理员/回收站/批量匹配）。
- 验证：vitest **12 files / 133 tests**（视觉改造时 121）、`vite build` 通过、E2E **5/5**、视觉 QA 12 页 × 1440/1024/768/390 无横向溢出、关键页面截图核对。
- 遗留：岗位公司/地点/薪资/最近编辑字段当时后端缺失（工作台/对比显示「未记录」）；真实 Dify 未跑；未做 axe/读屏审计。

## 2026-11-03 岗位页增强（公司名 / JD 图片 / 新建弹窗 / 分页）

- 授权：用户要求岗位页三项改造，并同意最小后端改动（`jobs.company`、`job_versions.jd_image`）。契约：`docs/handoffs/2026-11-03-jobs-page-contract.md`。
- 后端：迁移 `0019`（`batch_alter_table`，`jobs.company VARCHAR(200) NULL`、`job_versions.jd_image TEXT NULL`，旧数据 NULL→接口空串）；`JobCreate`/`JobVersionUpdate`/`GET /api/jobs` 透出两字段；`update_job_version` 的 `None=不修改、空串=清空`；非法图片前缀静默存 NULL，超长 422；`job_versions` 新建版本复制 `jd_image` 且摘要包含该字段。
- 前端：`Jobs.vue` 新建岗位改 `el-dialog`（名称必填/公司/JD 文字）；公司名展示于列表与报告头；JD 文字/图片双模式（canvas 压缩 ≤1600 边/0.85/800k，图片模式禁用 AI 提取并说明原因）；结构化要求说明卡 + 分类/权重/必选引导；左栏客户端分页每页 8 条 + 搜索回第 1 页；纯函数抽到 `pages/jobsPage.ts` 并补 12 个单测。
- 决策：公司名是 Job 级（同岗位新 draft 改公司会改变历史版本展示）；JD 图片存 data URL（与简历照片同模式），不做图片 OCR/自动提取；分页仅前端，不新增分页 API。
- 验证：后端 pytest **313 passed / 0 failed**（新增 8 例含迁移往返/版本复制）；前端 vitest **12 files / 133 tests**；`vite build` 通过；E2E **5/5**；迁移 `0018 → 0019 → 0018 → head` 往返通过；PG 开发库升级到 `0019`（列校验通过）；QA 12 岗位分页 1/2、新建弹窗、图片 JD 模式截图核对，4 宽度无横向溢出。
- 卡点/遗留：`services/job_versions.py` 原本不复制 `jd_image`，本批补上；岗位地点/薪资/最近编辑仍无字段；岗位报告仍要手动点匹配历史；图片模式不自动提取要求。

## 2026-11-03 简历页简化 + 参考项目 9 套模板

- 授权：用户要求（1）编辑页去掉页头统计/导出等，只留简历编写与实时预览；（2）去掉「版本与确认」，改为编辑后自动保存；（3）模板按 `D:\resume-builder\resume-builder` 的 9 套做。未授权测试/构建，本轮未跑测试套件。
- 前端：`Resumes.vue` 删除页头（标题/返回/字数/完成度/导出与模板）、完成度提示、版本与确认卡片、导出弹窗与 `DocumentPanel` 引用；只保留左编辑 + 右预览，预览顶栏显示「自动保存/已保存」；模块管理仍是图 4 式弹窗。自动保存沿用既有 900ms 防抖 + revision 乐观锁。
- 模板：新增迁移 `0021_resume_templates_reference.py`，插入参考项目 9 套（bizblue/open/titlebg/titlebglight/clean/classic/modern/elegant/compact），旧 6 套模板版本仅置 `published=False`、html/css 不动；`/api/templates` 返回 9 套。前端 `documentStudio.ts` 补 5 个新 layout 的缩略图骨架，模板文案去掉「六套」固定数量。
- 兼容：`preview`/`preview-html`/`preview.pdf`/`docx` 允许显式引用已下架模板（旧简历 layout 还指向旧版本）；`create_document` 仍拒绝未发布模板。
- 补充（同日第二轮）：编辑页预览顶栏加「模板」按钮，可直接换模板（写 `layout.template_version_id`，随自动保存持久化）；屏幕预览页边距从写死的 10mm/12mm 改为与 PDF 一致的 `margin_mm`（默认 16mm），同一模板的预览/导出留白一致，缓解“预览太紧凑”。
- 补充（同日第三轮）：模板弹窗改横排滑动（卡片固定宽 + scroll-snap，9 套一屏可横滑）；基础信息字段字号降到 12/13px、字段卡间距 16px、照片框 96px 且 `object-fit: contain`（竖版照片不再被方形裁切）；实时预览增加 50%–200% 缩放（`LivePreview` 新增 `zoom` prop，只重排不重新请求 HTML），预览顶栏显示百分比与重置。
- 补充（同日第四轮）：模板弹窗改成横排滑动卡片；照片框改 3:4（96×128）且 `object-fit: contain`；基础信息去掉每个字段的「移除」，统一「管理字段」弹窗开关，新增「主页/博客」字段，新建默认只显示姓名/求职意向/邮箱/电话（城市默认隐藏）；编辑页左上加「返回」；编辑区改为一个大盒子，模块之间用横线分隔，模块管理按钮移到盒子右上角。
- 补充（同日第五轮）：简历列表卡片右上角加「更多」（复制/重命名/删除）；侧栏可折叠为图标栏；移除全局顶部面包屑栏；编辑页改为铺满视口；缩放去掉重置；模块管理拖动修复（整行 draggable）、删上下移按钮、删除按钮改「删除模块」并加拖动提示；条目去掉上移/下移/显示开关；所有时间改为年月选择器 + 至今；项目经历改为「项目描述」；模块底部新增按钮改主色。
- 补充（同日第六轮）：列表卡片加更多菜单（复制/重命名/删除，删除二次确认）；侧栏可折叠为图标列；移除顶部面包屑栏并让编辑页铺满视口；缩放去掉重置；模块管理整行可拖拽、删上下移、删除按钮改文案并加拖动提示；条目去掉上下移与显示开关；时间统一年月选择器并支持「至今」；项目经历改项目描述；模块底部新增按钮改主色。
- 补充（同日第七轮）：侧栏折叠改为保留原有纵向占位、只隐藏文字（下方通知/回收站/设置也只留图标）；工作经历要点改为「工作描述」；模块底部新增按钮颜色改回墨色；列表三点菜单的删除改红色；拖动提示从编辑面板头移到模块管理弹窗。
- 验证：未按用户要求跑 pytest/vitest/build/e2e；后端仅做 py_compile 与 9 套模板 Jinja 冒烟渲染；PG 开发库已升级到 `0021`（15 模板 / 18 版本 / 9 发布）。同步改了受模板数量影响的 5 个后端测试断言，未执行。
- 遗留：编辑页不再有确认入口，草稿无法变成 confirmed，因此匹配/PDF/Word/投递目前不能用新编辑的简历（旧 confirmed 版本仍可预览/导出）；真实 Chromium 打印分页未验。

## 2026-11-03 文档统一 + 交接更新

- 范围：只改文档，不改代码。目标是让 `00`–`09`、`dev-log`、根 `HANDOFF-V1.5.md` 对“当前实现”给出一致口径。
- 统一方式：`01`/`02`/`04`/`05`/`07` 文首加 2026-11-03 V1.6 现状增量说明，明确历史段落是设计/历史基线；`00` 新增「当前现状基线」表；`08` 升 v0.17，更新 §2 状态表并新增 §8.5 V1.6 状态/证据/断点；`09` 升 v0.5 并新增 §0.4 V1.6 验收；`03`/`06` 注明 AI/决策边界未变。
- 模板与数据口径：当前模板墙 9 套（`0021`），旧 6 套停发；迁移 head 0021；`0020` 增 `updated_at`，`website` 字段/`city` 默认隐藏；简历复制/重命名端点；编辑页自动保存、无确认/导出 UI。
- 交接：根 `HANDOFF-V1.5.md` 标题改为「V1.5 → V1.6」，新增 §0 当前交接（交付范围/数据/断点/下一步/关键文件），保留 V1.5 历史正文并标注“以 §0 为准”。
- 验证：文档改动未运行测试/构建；所有“通过”数字均标注为最后一次完整门禁（2026-11-03 岗位页轮：pytest 313 / vitest 133 / E2E 5/5 / build 通过），V1.6 简历/模板改动未跑门禁。

## 2026-11-04 Step 7 本地一键启停补充

- 授权：用户要求启动脚本，并确认 Step 7 本地运行补充方案。
- 交付：根目录 `启动.cmd` / `停止.cmd` 调用 `scripts/local-run.ps1`，隐藏运行 API、Worker 与 Vite，仅监听本机；就绪后打开浏览器。运行日志与 PID/创建时间记录写入已忽略的 `.local-run/`，按进程身份停止整棵进程树；独占锁防止并发双击，重复启动复用完整服务，启动失败回收本轮进程。
- 边界：复用现有 Python 虚拟环境与 Node；不安装依赖、不执行迁移、不改 `.env`、不启动数据库/Dify、不配置开机自启。前端沿用开发服务器，不用于公网生产部署。停止前应等待业务任务完成；不实现进程异常自动恢复。
- 验证：`backend/.venv/Scripts/python.exe scripts/test_local_run.py` 通过（1 个端到端脚本用例，临时模拟 API/Worker/前端）；覆盖中文/空格路径、启动、重复启动、停止及重复停止、端口冲突、过期 PID 不误杀、Worker 启动失败回收。PowerShell 语法解析通过。
- 卡点：Windows Python 虚拟环境存在转发子进程，停止需包含进程树；PowerShell JSON 数组读取需避免额外嵌套，均由回归验证。测试使用文件捕获输出，避免后台进程继承管道导致测试等待。
- 未验证：未启动真实开发服务/Worker，未访问真实数据库或 Dify，未验证浏览器自动打开和资源管理器双击；未跑业务 pytest/vitest/build/e2e。全仓 `git diff --check` 报已有文档尾随空格，本轮不清理无关改动。
- 技能：ponytail（最小范围）、caveman（沟通）、Superpowers（方案、测试先行、完成前验证）；未使用 frontend-design，本轮不改页面。

## 2026-11-04 功能下线 / 投递改造 / 导入与编辑体验

- 授权：用户要求删除岗位与匹配/岗位对比/批量匹配/建议审核；投递跟踪改来源、公司名、JD（文字或图片）、简历 PDF、打招呼语、自我介绍、投递情况；修 PDF 简历导入内容错位；月份选择器改数字；段落富文本；预览重点加粗；结束提交 git。
- 前端：删除 Jobs/Compare/Batch/Suggestions 页面、路由、导航与专属 helper/spec；Workspace 不再请求 /api/jobs、/api/matches；Applications.vue 重写为独立记录列表 + 新建弹窗 + 状态更新；新增 `applicationAttachments.ts`（JD 图片校验/压缩）与 `RichTextEditor.vue`（B/I/U/列表/撤销重做）；App 加 `ElConfigProvider zh-cn`；预览层 CSS 强调 h1/h2/条目标题/时间/技能标签。
- 后端：迁移 `0022` 扩展 applications（source/company/jd_mode/jd_text/jd_image/resume_file_id/greeting/intro，旧 job/resume 列可空，旧数据不动）；创建投递支持独立记录，旧路径兼容；新增 `GET /files/{fid}/download` 仅 PDF；`resume_extract` 修「项目内简介误切章节/多项目按日期拆分/技术栈折行/教育专业长尾」；`_rich_text` 白名单 + Markup，DOCX 去 HTML 标签；渲染层加大章节标题字重字号。
- 边界：四个功能的后端 API/模型/数据保留未删，避免旧数据悬空/后续重加；投递页不再提供求职信/面试准备入口；旧 PDF 解析出的草稿需要重新上传才能得到修正结果。
- 验证：按用户要求未跑 pytest/vitest/build/e2e；仅 py_compile/app import、Vue SFC 解析、PDF 样本解析前后对比、迁移 `0022` 已应用到 PG 开发库。
- 遗留：富文本仅支持基础标签；预览/PDF 的章节标题放大是全局 CSS，模板个别覆盖可能生效不完全；旧 `/jobs` 等深链无 redirect；功能下线后的旧后端代码仍待后续清理。
- 追加（同日）：用户要求把四个页面加回；已从 `c25b348` 恢复 `Jobs.vue`/`Compare.vue`/`Batch.vue`/`Suggestions.vue` 与 jobsPage/compare/profileQuestions/suggestionType 及 spec，恢复路由与侧栏导航；Workspace 暂不恢复岗位/匹配卡片，后端无需改动。

## 2026-12-09 Step 7 CI 回归修复

- 简历富文本与 Jinja 模板统一使用 MarkupSafe 转义，纯文本换行仍渲染为 `<br>`。经用户确认，转义用例显式开启城市显示，保留原断言。
- 投递测试覆盖跳级、回退和从拒绝改为 Offer，校验追加事件。上传任务列表测试只断言本次上传新增的任务。回收站文档测试改用已发布的经典模板版本。
- E2E job 在 Node 安装前配置 pnpm 9。YAML 解析确认 pnpm 安装与 E2E 脚本顺序，GitHub Actions 待推送后验证。
- 本地后端全量 313 通过，1 条 Starlette 弃用警告。编译检查与 `git diff --check` 通过。

- Step 7 补充：E2E 的 Vite 显式绑定 `127.0.0.1`，失败时向 stdout 输出各进程日志最后 50 行。本地运行通过就绪检查并执行五条流程，三条通过。简历导出按钮定位超时，投递流程断言失败。失败输出包含三份进程日志的标题和 Vite 就绪地址。
- Step 7 E2E 回归：PDF 用例通过公开 API 验证 Worker 生成、下载与页数。投递用例通过详情弹窗保存状态，再通过 API 确认历史事件追加。本地 Chrome 冒烟 5/5 通过。
