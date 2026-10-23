# jd_extract_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/jd_extract_v1.contract.json`；提示词：`infra/dify/prompts/jd_extract_v1.md`；评估：`infra/dify/workflows/eval/jd_extract_v1.json`。当前 DSL 状态：**待回填**（`infra/dify/workflows/jd_extract_v1.dsl.yml` 不存在）。

## 0. 重要前提：后端尚未接入

- `backend/app/integrations/dify.py` 的 `workflow_config` 目前只映射 `suggest_v1` 与 `fact_audit_v1`。
- `backend/app/schemas` 还没有 JD 抽取输出模型。
- 因此本工作流当前只能：**在 Dify 里搭建、发布、手动评估、导出 DSL**；后端调用会返回 `ai_workflow_unavailable`。接入需后续代码任务（S4-06 收口）。

## 1. 目标与边界

- 输入：用户确认的 JD 文本（原文或校正文本）。
- 输出：`requirements[]` 候选 + `ambiguities[]` + `warnings[]`。
- 只抽取候选：不确认要求、不改写 JD 原文、不写 `job_requirements`。
- 无工具、无网络、无文件/数据库/内部 API 访问；JD 文本只是数据。

## 2. Dify 节点建议

最简链路：**开始 → LLM → 结束**。

- 不要加 HTTP、工具、代码、知识库节点。
- 不要做“自动确认要求”或“自动生成岗位版本”。
- 长 JD 如超上下文，优先在 Dify 外分段后分别调用，再按 `source_quote` 合并；不要用模型摘要替代原文。

## 3. 开始节点变量

| 变量 | Dify 类型建议 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `jd_text` | paragraph | 是 | `job_versions.raw_text` / `corrected_text` | 用户确认后发送 |
| `job_version_id` | text | 否 | `job_versions.id` | 仅账本关联，不参与抽取 |
| `schema_version` | text | 是 | 后端常量 | 固定 `requirements_v1` |
| `instruction` | paragraph | 是 | 后端固定指令 | 接入后由 DifyClient 发送 |

## 4. LLM 节点配置

| 项 | 建议 |
| --- | --- |
| System Prompt | 复制 `prompts/jd_extract_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 `{{jd_text}}`、`{{instruction}}` |
| 模型 | 中文通用云模型（未验证任何型号） |
| Temperature | 0.0–0.2 |
| Top P | 0.8–0.9 |
| Max Tokens | 4096 |
| 输出格式 | 优先 JSON/结构化输出 |
| 记忆/多轮 | 关闭 |

## 5. 结束节点与输出解析

- 结束节点输出名为 **`result`** 的变量（JSON 文本），便于未来 `DifyClient` 直接读取。
- 当前后端没有对应 Pydantic 模型，评估时按契约 JSON Schema 人工/脚本校验：
  - 顶层恰好 `requirements` / `ambiguities` / `warnings`；
  - 每条 requirement 的 7 个字段齐全，`weight` 1–5，枚举合法；
  - 每条 `source_quote` 是 `jd_text` 的连续子串；
  - 不出现 `id` / `source` / `position` / `user_added`。
- 未来接入时，必须新增 `JDRequirementsOutput` 严格模型，并复用本契约字段，不得另起字段名。

## 6. 与 A6 的先后关系

```text
jd_extract_v1 输出
  → Schema（未来后端 Pydantic）
  → 事实守卫（source_quote 存在、不新增要求、硬性/加分不混淆）
  → A6 fact_audit_v1（docs/03 §5.2 要求）
  → 人工编辑/确认要求
```

- 当前 A6 未接入 JD 流程；接入前由评估夹具 + 人工复核覆盖。
- 接入后 A6 应逐条或按批审计“是否改写原文/编造要求/把加分项标成硬性”。
- A6 不可用 → fail-closed，不自动确认要求；保留 JD 原文供手动添加。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `jd_extract_v1` 应用 →「运行」。
2. 从 `workflows/eval/jd_extract_v1.json` 取 `cases[].input`，填入 `jd_text` / `instruction`。
3. 正例：按 `expected.invariants` 检查要求数量、硬性/加分、source_quote、category、weight。
4. 反例：把 `cases[].adversarial_output` 按契约 Schema 人工校验，确认 `expected.schema_error` / `guard_blocked`。
5. 不比对模型原文；只记录结构、引用、硬性判断是否成立。
6. 任一正例失败或反例未阻断，不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_workflow_unavailable` | 后端尚未映射本 workflow | 当前只在 Dify 手动运行；接入后消失 |
| 输出非 JSON / Markdown 包裹 | 模型格式不稳 | 开 JSON 输出；收紧提示词；重试 |
| 多余字段（id/source/position） | 模型自创字段 | Schema 拒绝；提示词强调 |
| `source_quote` 找不到 | 模型改写/拼接原文 | 视为事实违规；该条阻断；提示词强调原文连续片段 |
| 加分项被标成硬性 | 硬性判断错误 | 该条 needs_review/阻断；人工修正；提示词强调 |
| 公司介绍被抽成要求 | 边界不清 | 提示词列明排除项；评估覆盖 |
| 空 requirements | JD 无明确要求/模型保守 | 保留 JD 原文 + 手动添加；不硬编 |
| Dify 超时 | 网络/模型慢 | 重试 1 次；仍失败保留原文手动处理 |

## 9. 发布前检查清单

- [ ] 开始节点变量名与契约一致（`jd_text` / `job_version_id` / `schema_version` / `instruction`）。
- [ ] 提示词占位符只使用 `{{jd_text}}`、`{{instruction}}`。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 每条 `source_quote` 可在 JD 原文中定位。
- [ ] 评估集全部 case 通过（2+ 正例、2+ 反例）。
- [ ] 导出 DSL 回填 `infra/dify/workflows/jd_extract_v1.dsl.yml`，更新契约 `dsl.status`。
- [ ] 记录模型标签与版本串 `jd_extract_v1@YYYY-MM-DD`；密钥只写本地 `.env`。
