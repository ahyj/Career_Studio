# suggest_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/suggest_v1.contract.json`；提示词：`infra/dify/prompts/suggest_v1.md`；评估：`infra/dify/workflows/eval/suggest_v1.json`。当前 DSL 状态：**待回填**（`infra/dify/workflows/suggest_v1.dsl.yml` 不存在）。

## 1. 目标与边界

- 输入：用户确认的 A0 快照（简历条目 + 可选岗位要求/匹配状态）。
- 输出：`SuggestionOutput` 严格 JSON（suggestions/questions/no_suggestion）。
- 只产出候选：不确认、不应用、不改匹配分数/状态、不写 confirmed 版本。
- 无工具、无网络、无文件/数据库/内部 API 访问；简历与 JD 内容都只是数据。

## 2. Dify 节点建议

最简可信链路：**开始 → LLM → 结束**。

- 不要加 HTTP 请求、工具、代码执行、知识库检索节点。
- 不要在 Dify 内做“自动应用”或“自动确认”。
- 如需重试，使用 Dify 节点重试或后端重试；不要用循环节点反复改写。

## 3. 开始节点变量

| 变量 | Dify 类型建议 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `snapshot` | object / JSON | 是 | `ai_preparations.scope` | 含 included/excluded/脱敏/可选 job |
| `items` | array[object] / JSON | 是 | `scope.included` | 仅用户勾选且 visible |
| `job` | object / JSON | 否 | `scope.job` | 可能为 `null` |
| `match_id` | text | 否 | `scope.match_id` | 可能为 `null` |
| `instruction` | paragraph | 是 | 后端固定指令 | 每次调用都发送 |

> **未验证**：Dify 开始节点是否能接收 `null` 的 object/text 变量。若测试运行报错，先确认 Dify 版本支持的类型；必要时由后端改为发送 `{}` / `""`（属于后续代码改动，不在本次资产范围）。

## 4. LLM 节点配置

| 项 | 建议 |
| --- | --- |
| System Prompt | 复制 `prompts/suggest_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 5 个占位符 |
| 模型 | 中文通用云模型，具体型号以 Dify 工作区已配置为准（未验证任何型号） |
| Temperature | 0.2–0.4 |
| Top P | 0.8–0.9 |
| Max Tokens | 4096 |
| 输出格式 | 若 Dify 支持 JSON/结构化输出则开启；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

## 5. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`backend/app/integrations/dify.py` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；若结束节点用别的变量名，客户端会拿到整包 outputs，导致 Schema 失败。
- 后端会用 `SuggestionOutput` 严格校验：未知字段、缺必填、Markdown 代码块、尾随逗号都会 `ai_schema_error`。
- `SuggestionOut` 允许 `suggestion_type=none`（信息不足/不建议改）；none 仍须完整结构化，`after_text` 与 `before_text` 一致、`fact_adding=false`，不得借机新增事实。
- `suggestions[].rationale` 仍必填；`questions[].rationale` 可选，若提供语义上应为非空文本（最长 1000）；提示词要求不要返回空串，后端容错：`""` 会归一化为未提供（`None`），不会 `ai_schema_error`；超长（>1000）仍拒绝。
- 随后执行确定性守卫：item/field 白名单、`before_text` 完全一致、数字/日期序列一致、`requirement_id` 白名单、建议条数上限。

## 6. 与 A6 的先后关系

```text
suggest_v1 输出
  → SuggestionOutput Schema
  → 后端确定性守卫（引用/原文/数字/日期/条数/要求白名单）
  → 逐条调用 fact_audit_v1（独立 workflow）
  → 人工逐条接受/修改/拒绝
  → 应用为新 draft（不覆盖 confirmed）
```

- A6 在 suggest_v1 **之外**，不要把审计逻辑塞进本工作流。
- A6 返回 `blocked` 或 A6 不可用 → 该建议不可应用，整体 fail-closed。
- 注意：后端确定性守卫**不做实体子集检查**；实体/职责范围/新增成果依赖 A6 + 人工。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `suggest_v1` 应用 →「运行」。
2. 从 `workflows/eval/suggest_v1.json` 取 `cases[].input`，逐字段填入开始节点。
3. 执行后：
   - 正例：检查 `expected.schema/guard/audit` 是否为 pass，且 `expected.invariants` 全部成立；
   - 反例：把 `cases[].adversarial_output` 交给后端 Schema/守卫，确认得到 `expected` 中的 `schema_error` / `guard_blocked` / `audit_blocked`；
   - 同时确认模型实际输出没有出现 `expected.forbidden` 中的内容。
4. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
5. 任一正例失败、或任一反例未被阻断/未被拒绝，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 代码块、多余字段（score/audit_status）、suggestion 缺 rationale | 收紧提示词；开 JSON 输出；后端拒绝即 fail-closed |
| 变量渲染不是合法 JSON | object/array 变量被渲染成 Python repr | 改 Dify 变量类型或用 `tojson`；测试运行确认 |
| `ai_fact_violation`（原文不匹配） | `before_text` 被改写/截断 | 提示词强调逐字符复制；降低温度 |
| `ai_fact_violation`（数字/日期） | after_text 新增/删除数字日期 | 提示词强调序列完全一致；重试 |
| A6 `blocked` | 新增实体/职责升级/新成果 | 展示违规原因；不可应用；用户手动改 |
| A6 不可用/超时 | Dify 审计 workflow 故障 | fail-closed；提示“审计不可用，已阻止” |
| Dify 超时 | 网络/模型慢 | 仅网络类错误重试 1 次；仍失败 `ai_provider_error` |
| 输出为空/无建议 | 输入无可用字段或模型保守 | 允许 `no_suggestion`/`questions`；不硬编 |

## 9. 发布前检查清单

- [ ] 开始节点 5 个变量名与契约完全一致。
- [ ] System/User 提示词来自 `prompts/suggest_v1.md`，未改占位符。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行能返回严格 JSON，且无 Markdown 包裹。
- [ ] `suggestion_type=none` 的条目仍满足 before_text/evidence/数字日期不变量，after_text 与 before_text 一致。
- [ ] 评估集全部 case 通过（2+ 正例、2+ 反例）。
- [ ] 导出 DSL 回填 `infra/dify/workflows/suggest_v1.dsl.yml`，状态从 `pending_backfill` 更新。
- [ ] 本地 `.env` 填 `DIFY_SUGGEST_*`（密钥不发聊天），重启后端/Worker。
- [ ] 运行账本记录 `workflow_version`（建议 `suggest_v1@YYYY-MM-DD`）。
