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
