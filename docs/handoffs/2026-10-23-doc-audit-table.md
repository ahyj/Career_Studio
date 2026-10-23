# 2026-10-23 文档-代码一致性审计表（供 docs/08 引用）

> 来源：2026-10-23 只读审计（workbuddy subagent）。docs/01–07 是设计目标态，不代表已实现；本表是差异清单的原始输入。

| ID | 类型 | 一句话结论 | 处置 / 归属 |
| --- | --- | --- | --- |
| D01 | 未实现 | docs/02 承诺 21 表，实际 16 表（缺 templates/template_versions/documents/applications/application_events） | 文档标“规划中”；Step 5/6 建表 |
| D02 | 代码偏离 | resume_items 用 item_type、无 section；resume_versions 无 job_version_id/source | Step 5/6 迁移时对齐或文档标差异 |
| D03 | 代码偏离 | files/file_texts/jobs/job_versions/ai_* 大量字段命名与缺失（status/kind/pages/warnings/raw_text/revision 等） | Step 4/5/6 收口时分批对齐 |
| A01 | 文档过时 | docs/02 写 `/api/v1`，契约-S0 与代码是 `/api` | **已定：保持 `/api`，Batch A 改 docs/02** |
| A02 | 代码偏离 | 错误体文档 `{code,message,details?}`，代码 `{detail:{code,message}}` | Batch B 统一为顶层（含前端/测试） |
| A03 | 未实现 | 文档承诺分页 page/page_size + 统一列表结构，代码返回裸数组 | 文档标规划或后续补分页 |
| A04 | 文档过时 | AI 端点文档（/ai/prepare、PATCH /ai-suggestions 等）与实现不一致 | docs/02 端点表按现状标注 |
| A05 | 文档过时 | 错误码表含未实现码、缺实际码（invalid_file/job_has_no_requirements 等） | 补“实际错误码表”，规划码标注 |
| A06 | 未实现 | jobs revision 乐观锁、Idempotency-Key 全覆盖、retry_of_id 未写 | 记遗留；文档标“仅简历+AI” |
| AI01 | 未实现 | docs/03 有 WF-01～06，代码只接 suggest/audit；jd/resume 未接 | Step 4 收口（等用户 Dify 配置） |
| AI02 | 代码偏离 | 确定性实体子集/新增条目守卫未实现（§10.3 规则 5/7） | P1-7 实现 + 测试 |
| AI03 | 代码偏离 | 账本缺 model/prompt_set_version/input_hash/tokens/engine_run_id/decided_at | 文档标“最小账本”，必要时后续补列 |
| AI04 | 文档内部冲突 | §5.4/§8.7 与 §10.2 不一致（evidence_ids 含 req_*、顶层 severity、none、questions 泛型） | **已冻结 §10.2 为正式契约；Batch A 修示例** |
| AI05 | 文档过时 | infra/dify README/spec 仍按旧口径（无 none/value、强制 rationale） | Dify 资产校正任务修复 |
| AI06 | 文档内部冲突 | task_type 命名：docs/07（extract_requirements/audit）vs 契约-S0（jd_extract/fact_audit） | 冻结 docs/07 + aliases，接 jd/resume 时执行 |
| P01 | 未实现 | docs/01 的 7 导航/18 页面 vs 前端 4 路由；无文档/投递/资料库/设置页 | Step 7 收口 |
| P02 | 未实现 | 编辑器 debounce/脏检查/离开提示/确认勾选缺失 | Step 2 收口 / Step 7 |
| P03 | 未实现 | 匹配报告无硬性/unknown 分组、无 <60% 参考值 | Step 3 收口 |
| P04 | 代码偏离 | 匹配规则别名少、无规则配置版本化、12 用例不足 | Step 3 收口 |
| E01 | 代码偏离 | tasks 缺 progress/lease_token/error_message/started_at/finished_at；kind 枚举不同 | Step 1 收口 |
| E02 | 代码偏离 | 上传在请求内同步提取；Worker 无恢复循环 | Step 1 收口 |
| E03 | 未实现 | 文档技术栈（httpx/structlog/ruff/pyright/Playwright/ESLint/openapi-*）未安装 | Step 5 前补运行依赖；Step 7 补质量工具 |
| E04 | 未实现 | CI 仅 pytest + build，缺 lint/typecheck/迁移/e2e | Step 7 收口 |
| E05 | 文档过时 | docs/07 仓库结构（scripts/api/components/layouts/stores/types/e2e）多数未建 | 文档标“待建” |
| S01 | 已同步 | revision/409/400 语义与实现一致 | 补前端组件级 409 测试 |
| S02 | 已同步 | 服务端 HTML 预览 + sandbox 与实现一致 | Step 5 换模板时补 CSP |
| S03 | 已同步 | 7 表基线迁移与 conftest 一致 | 补 test_migrations.py |
| S04 | 已同步 | Dify 契约与 infra 资产方向一致 | 资产入库；DSL 待用户导出回填 |
| X01 | 文档内部冲突 | Dify 时点（06）、岗位版本归属（01/05）、设置范围（01）、文档份数（01/04/06） | Batch A 修单一事实源 |

## 文档内部矛盾 Top 5（Batch A 要修）

1. Dify 时点：docs/06 旧结论“Dify V1.1” vs docs/07 ADR-012“MVP 唯一生产路径”；
2. 岗位版本历史：docs/01/05 列为 V1.1 vs docs/02/04 当 MVP 核心；
3. 设置/Dify 配置：docs/01“MVP 不做” vs FR-SET-01 P0；
4. A6 severity：顶层 vs 每条 violation vs 必填三种写法（以 §10.2 为准）；
5. API 前缀/错误体：docs/02 vs 契约-S0 vs 代码三方不一致（前缀已定 `/api`；错误体 Batch B）。

## Step 门禁（审计结论）

| Step | 状态 | 主要缺口 |
| --- | --- | --- |
| 0 | 部分 | ruff/pyright、OpenAPI 类型链、7 导航、CI lint/typecheck |
| 1 | 部分 | Repository 层、下载端点、上传/任务 UI、提取迁 Worker、E2E |
| 2 | 部分 | 8 类 Schema、编辑器增删拖拽、debounce/脏检查、确认勾选、2 模板、E2E |
| 3 | 部分 | 规则配置版本化、12 用例、报告分组/参考值、E2E |
| 4 | 未达成 | jd/resume 接入、实体守卫、真实 Dify smoke、Mock E2E、账本字段 |
| 5 | 未开始 | tables/documents、Jinja2/Playwright、预览=PDF |
| 6 | 未开始 | applications/application_events、状态机 |
| 7 | 未开始 | 5 条 e2e、五态/响应式、演示数据、发布回滚文档 |
