# 2026-11-02 前端视觉改造契约（证据工作室）

> 依据：`C:\Users\00\Desktop\Career-Studio-前端设计规范.md`（v1.0，Achromatic ledger）。
> 授权：用户 2026-11-02「只修改前端页面，其他功能不能修改；若需要修改须经我同意」。
> 原型参考（只读）：`C:\Users\00\.codex\visualizations\2026\11\01\01a19797-7d9b-73d2-8492-eaa215cd155e\career-studio-demo\`（index.html / style.css / app.js）。

---

## 0. 硬边界

1. **只改 `frontend/src/` 下的页面/组件/样式**；不改后端、API 契约、路由行为、数据模型、测试逻辑。
2. 不改业务逻辑：脚本里的 fetch、ref、computed、watch、保存/确认/提交/轮询、权限分支一律保留；只允许为展示新增只读 computed（不得新增后端接口）。
3. 保留全部功能入口（规范明确：登录、注册、管理员、回收站、批量匹配等 Demo 未画页面不得删除）。
4. 不新增依赖；不引入第二套 UI 库；Element Plus 继续按需 import（项目未全局注册）。
5. 不改 `AGENTS.md`、`Vibe/`、`.env`、CI；不写真实简历/JD/联系方式。
6. 需要后端/API/数据模型变更才能实现的效果 → 停手，报 Lead，由 Lead 向用户申请。

---

## 1. 全局设计令牌与共享样式（Lead 已落地，直接用）

已新增并在 `main.ts` 引入：

- `frontend/src/styles/tokens.css`：CSS 变量（颜色/字体/间距/圆角/布局/Element 主色）
- `frontend/src/styles/base.css`：重置、排版、通用组件（`.page-head` `.panel` `.panel-pad` `.panelhead` `.btn` `.iconbtn` `.link` `.pill` `.tabs`? 表格、`.field` `.empty` `.note` 等）
- `frontend/src/styles/element-plus.css`：Element Plus 主题覆盖
- `frontend/src/styles/shell.css`：侧栏 / 顶部路径栏 / 移动端顶栏与抽屉

**页面必须使用这些变量与类，不要写死绿系颜色（#28664f 等旧色全部淘汰）。**

关键变量：`--ground #f5f6f7`、`--surface #fff`、`--ink #202326`、`--muted #646970`、`--line #e7e9ec`、`--soft #eef0f2`、`--accent #1d5fbf`、`--positive #286846`、`--warn #8a5b17`、`--radius 12px`、`--radius-sm 6px`。

排版：页面标题 28px/600（手机 24px）、区域标题 16px/600、正文 14px/1.65、次要 13px、元信息 12px；表格与计数 `tabular-nums`。
间距：4px 基础，常用 8/12/16/20/24/40；页面左右留白由外壳控制，页面不要重复加。
圆角：面板 12px，按钮/输入 6px，标签 4px。
阴影：静止面板无阴影；只有弹窗/抽屉/下拉用 `--shadow-overlay`。

## 2. 外壳（Lead 已改，页面配合）

- 侧栏 224px（≤1150px 200px），fixed；`≤680px` 隐藏，改 56px 移动顶栏 + 抽屉导航。
- 顶部路径栏 70px（移动 45px）：左「个人工作空间 / 当前页面」，右日期 + 通知。
- 页面只写自己的内容；不要再自带侧栏/整页背景色；页面根节点不要再限制 `max-width: 900px` 之类的外层白边（按规范主内容铺满外壳内容区，除规范要求的双栏宽度）。
- 每个页面只保留一个 `h1`（页码标题在 `.page-head h1`，移动端 24px）。

## 3. 通用组件规则

- 主按钮：墨色填充白字（Element `el-button type="primary"` 已主题化；原生按钮用 `.btn.primary`）。
- 次按钮：白底 + 中性边框（`.btn` 或 `el-button`）。
- 文本入口：`.link`，悬停下划线。
- 表单：标签在字段上方（`.field-label`），不能只用 placeholder。
- 标签：`.pill` / `.pill.ok` / `.pill.warn` / `.pill.info`，必须带文字，不单独用颜色表达状态。
- 表格：无斑马纹；身份列优先；数值列右对齐加 `.num`；次行元信息用 `.muted`。
- 展开证据：`<details>` 或 Element 折叠；触发点是要求本身，展开显示引用与来源。
- 加载：保留布局骨架（`.skeleton` 或 el-skeleton 非动画）；错误就地说明 + 恢复入口；禁用按钮要说明原因。
- 动效 150–180ms，不做进场编排/漂浮；已提供 `prefers-reduced-motion` 全局关闭。
- 响应式：1440/1024/768/390 全部验证；页面不能横向溢出（表格只在 `.tablewrap` 内滚）；≤900px 双栏上下堆叠；≤680px 单列。

## 4. 页面要求（按设计规范 §5）

### 4.1 工作台（`Workspace.vue`）
- 标题「把下一步，落到实处。」+ 说明文案；右侧「新建简历」入口（路由 /resumes）。
- 主列 + 约 310px 辅助列（≤900px 堆叠）。
- 左上「当前目标岗位」：公司、岗位、当前简历版本、最近编辑时间 —— 数据只能来自现有只读接口（如 `/api/overview`、`/api/jobs`、`/api/resumes`、`/api/applications`、`/api/documents`、`/api/matches`），缺数据时如实空态，不补造。
- 岗位下方四段流程（经历整理 / 匹配完成 / 建议核对 / 投递材料），当前段用证据蓝。
- 主要动作「继续审核」+ 匹配分数 + 待审核数量（数量来自实际数据）。
- 右上「当天待办」；左下最近 3 条投递（岗位/公司/阶段/引用版本）；右下最近活动；底部人工确认说明「你的事实，你来确认。」。
- **不放 KPI 卡片行**（原 `.stats` 五项卡片删除；对应 E2E 由 Lead 更新）。

### 4.2 我的简历（`Resumes.vue` + 三个组件）
- 编辑/预览约 `0.9fr : 1.1fr`、间距 24px（≤900px 切换「编辑/预览」而不是双窄栏）。
- 编辑区顺序：基础信息 → 已添加模块（保留模块拖拽、字段模块化、空模块不显示、照片）→ 底部「版本与确认」。
- 版本/确认区仍固定在编辑区底部；确认后只读等交互不变。
- 预览区：浅灰工作台 + 白色纸张；顶部「实时预览 / 纸张信息 / 模板选项」；保留服务端实时预览（shadow DOM，不得换成前端绘制）与导出面板（PDF/Word/历史）。
- 规范 §5.2 的「模块顺序」区块不要另加一套，模块拖拽已满足；不得删除现有功能。
- 组件：`TemplatePicker.vue`（弹窗）、`LivePreview.vue`（只改外壳观感，不改 shadow 内服务端 HTML 结构）、`DocumentPanel.vue`（导出面板）。

### 4.3 岗位与匹配（`Jobs.vue`）
- 桌面左侧约 290px 岗位列表（保留搜索/选择），右侧匹配报告；≤900px 列表横向滚动、报告在下。
- 报告：岗位/公司/对照简历版本；摘要三项（匹配分数、要求覆盖率、待补充信息）；要求逐条：原文、状态（有证据/部分证据/信息不足，必须文字）、经历引用、来源、「查看经历」展开证据。
- 现有 JD/要求编辑、版本历史、diff、生成匹配、导出等入口全部保留，只调整布局与样式（可放入报告上方折叠区/侧栏，不删）。

### 4.4 岗位对比（`Compare.vue`）
- 只读对照表：公司、岗位、匹配分数、地点、薪资、待补充事实；数值右对齐；表格容器横向滚动。
- 表格下依据总结 + 返回简历补充经历入口；不虚构录用概率/推荐结论。

### 4.5 建议审核（`Suggestions.vue`）
- 主列建议列表 + 右侧约 280px 本轮摘要（≤900px 堆叠，摘要不强行拉满）。
- 原文/候选并排，候选极浅蓝底；来源、事实检查、拒绝/修改/接受；所有既有规则（未全部决定不能生成草稿、新增事实单独确认、审计以真实结果为准）保持。

### 4.6 投递跟踪（`Applications.vue`）
- 四列看板：待投递 / 已投递 / 面试中 / 已结束（映射现有状态：pending / applied+screening+assessment / interview / offer+rejected+withdrawn；展示分组不替代后端状态机）。
- 卡片：公司、岗位、关键日期、固定简历版本、更新入口；保留 `.app-card` 类名与现有按钮文案（E2E 依赖）。
- 保留求职信、面试准备、统计、导出（规范 §5.6 明确保留）。
- ≤900px 看板两列、≤680px 单列堆叠。

### 4.7 资料库（`Library.vue`）
- 顶部材料添加区（PDF/Word/Markdown 说明），下方列表：文件名、类型、大小、提取状态、查看文本。
- 保留真实四态（loading/empty/error/success），不做 Demo 的状态切换器。
- 保留上传/提取/删除/查看全文等全部现有操作。

### 4.8 通知（`Notifications.vue`）
- 简洁时间列表 + 全部已读；未读用小标记 + 文字，不用颜色单独表达。

### 4.9 设置（`Settings.vue`）
- 三分区：个人工作空间 / AI 与隐私 / 数据与备份；桌面左说明 + 右设置面板（`.settingsrow` 栅格），≤900px 上下排列。
- 隐私区容器加 `id="privacy"`（侧栏「隐私说明」链接到 `/settings#privacy`）。
- 保留现有全部设置项与只读语义（AI 只读、密钥在后端、发送前确认不可关闭等）。

### 4.10 其他页面（保留并统一视觉）
- 登录/注册（`Login.vue`、`Register.vue`、`AuthShell.vue`）：整屏左右分栏或居中卡片，不使用工作区侧栏；输入/按钮/错误态用令牌。
- 批量匹配（`Batch.vue`）、回收站（`Recycle.vue`）、管理员（`Admin.vue`）：沿用同视觉语言（面板/表格/按钮/标签/空态/错误态），不删任何入口与操作。

## 5. 文件所有权

| 施工方 | 文件 |
| --- | --- |
| Lead | `App.vue`（已改）、`main.ts`（已改）、`styles/*`（已建）、`e2e/run_e2e.py`（Lead 更新） |
| agent-shell-pages | `pages/Workspace.vue`、`pages/Notifications.vue`、`pages/Settings.vue`、`pages/Login.vue`、`pages/Register.vue`、`components/AuthShell.vue` |
| agent-resume | `pages/Resumes.vue`、`components/TemplatePicker.vue`、`components/LivePreview.vue`、`components/DocumentPanel.vue` |
| agent-jobs | `pages/Jobs.vue`、`pages/Compare.vue`、`pages/Batch.vue`、`pages/Suggestions.vue` |
| agent-ops | `pages/Applications.vue`、`pages/Library.vue`、`pages/Recycle.vue`、`pages/Admin.vue` |

禁止跨组修改；改公共样式需求报 Lead。不得修改 `*.spec.ts`（除非只是补充展示层测试，且先问 Lead）。

## 6. 验收

- `cd frontend && npx vitest run`：现有 121 tests 全绿（不得改动逻辑导致失败）。
- `npx vite build` 通过。
- 自查 1440 / 1024 / 768 / 390 宽度：无页面横向溢出；每页一个 h1；键盘焦点可见；按钮禁用有原因说明。
- 保留既有 E2E 钩子：`.page-head h1`（每页 h1 文案可改，仅工作台由 Lead 同步 E2E）、`.file-row`、`.doc-row`、`.app-card`、`.channels article`、`.timeline li`、`.cover-body`、`.prep-question`、`.notice`。
- 不新增依赖、不新增全局状态、不改 API。

## 7. 已知取舍

- 规范 §5.1 工作台的「当前目标岗位/待办/最近活动」若现有接口数据不足，用真实可得数据 + 空态，不新增后端接口。
- 投递看板四列是展示分组，状态更新仍走后端原有动作；不得允许界面绕过服务端状态校验。
- 预览纸张仍是服务端模板 HTML（shadow DOM），只换外壳观感。
