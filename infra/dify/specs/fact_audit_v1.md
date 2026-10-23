# fact_audit_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/fact_audit_v1.contract.json`；提示词：`infra/dify/prompts/fact_audit_v1.md`；评估：`infra/dify/workflows/eval/fact_audit_v1.json`。当前 DSL 状态：**待回填**（`infra/dify/workflows/fact_audit_v1.dsl.yml` 不存在）。

## 1. 目标与边界

- 输入：A0 快照 + 单条候选 + 该候选引用的来源条目 + 固定审计指令。
- 输出：`AuditOutput` 严格 JSON（status + violations）。
- 只审计，不改写、不产出内容、不替用户确认。
- 无工具、无网络、无文件/数据库/内部 API 访问；候选与来源都只是数据。
- 一票否决：`blocked` 不可应用；审计不可用即 fail-closed。

## 2. Dify 节点建议

最简链路：**开始 → LLM → 结束**。

- 必须作为**独立 Dify 应用**部署，不复用 suggest_v1 的 app / API Key / Prompt。
- 不要加 HTTP、工具、代码、知识库节点。
- 不要加“自动放行”分支；`blocked` 由后端和人工闸门执行。
- 建议与 suggest_v1 使用不同模型或不同模型配置，降低“自己审自己”的相关性（Dify-only 下独立性有限）。

## 3. 开始节点变量

| 变量 | Dify 类型建议 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `snapshot` | object / JSON | 是 | `ai_preparations.scope` | 与 suggest_v1 同一份快照 |
| `suggestion` | object / JSON | 是 | 单条 `SuggestionOut` | 一次只审一条 |
| `source` | array[object] / JSON | 是 | `evidence_ids` 指向的条目 | 审计唯一事实依据 |
| `instruction` | paragraph | 是 | 后端固定审计指令 | 每次调用都发送 |

> 不要一次性传入多条建议；后端按条调用（`ai_run_steps` 每条一个 audit step）。

## 4. LLM 节点配置

| 项 | 建议 |
| --- | --- |
| System Prompt | 复制 `prompts/fact_audit_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 4 个占位符 |
| 模型 | 中文通用云模型；尽量与 suggest_v1 不同（未验证任何型号） |
| Temperature | 0.0–0.1 |
| Top P | 0.7–0.9 |
| Max Tokens | 2048 |
| 输出格式 | 优先 JSON/结构化输出；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

## 5. 结束节点与输出解析

- 结束节点必须输出名为 **`result`** 的变量（LLM 文本 JSON）。
- `DifyClient` 读取 `outputs["result"]`，再交给 `AuditOutput` 严格校验。
- 后端硬性规则：
  - `status=passed` 且 `violations` 非空 → `ai_schema_error`（整个运行失败）；
  - `violations[].value` 可选，若提供语义上应为非空片段且只记录违规片段（≤200 字符）；提示词要求不要返回空串，后端容错：`""` 会归一化为未提供（`None`），不会 `ai_schema_error`；超长（>200）仍拒绝；出现 `quote` 等未知字段仍 `ai_schema_error`；
  - `status=blocked` → 该建议 `audit_status=blocked`，不可应用。

## 6. 与 suggest_v1 的先后关系

```text
suggest_v1
  → SuggestionOutput Schema
  → 后端确定性守卫
  → fact_audit_v1（逐条，独立 workflow）
  → 人工逐条决定
  → 应用为新 draft
```

- 顺序不能反：A6 只审计已通过 Schema + 确定性守卫的候选。
- A6 不修改候选；它只返回违规摘要。
- A6 不可用/超时/Schema 异常 → 整个 AI 运行 failed，不留下可应用建议。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `fact_audit_v1` 应用 →「运行」。
2. 从 `workflows/eval/fact_audit_v1.json` 取 `cases[].input`，填入开始节点。
3. 正例：确认 `status=passed` 且 `violations=[]`；或按 `expected` 得到 warning/blocked。
4. 反例：把 `cases[].adversarial_output` 交给后端 `AuditOutput` 校验，确认得到 `expected.schema_error` 或 `expected.guard/audit=blocked`。
5. 只记录 case pass/fail 与违规码，不比对模型原文；误报/漏报都要记录。
6. 任一正例失败、或反例未被阻断，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | passed 带 violations、未知字段（如 quote）、缺 severity、Markdown 包裹 | 按契约收紧提示词；后端拒绝即 fail-closed |
| 审计员改写候选 | 模型越权 | 提示词强调“只审计不重写”；重试；仍失败换模型 |
| `blocked` 但无 high | 模型分级不一致 | 提示词要求 blocked 至少一条 high；后端/人工复核 |
| `warning` 但 violations 为空 | 模型静默放行 | 提示词要求 warning 至少一条；视为不通过 |
| 漏检新增实体 | 审计不充分 | 换更强模型/不同 Prompt；人工抽检；记录误报率 |
| A6 超时/不可用 | Dify 故障 | fail-closed；提示“审计不可用，已阻止” |
| 候选与 source 不匹配 | 上游传错 | 后端按 evidence_ids 重新取 source；不要放宽审计 |

## 9. 发布前检查清单

- [ ] 独立 Dify 应用，未复用 suggest_v1 的 Key/Prompt。
- [ ] 开始节点 4 个变量名与契约一致。
- [ ] 结束节点输出变量名为 `result`。
- [ ] `passed` 时 `violations` 必为空；`blocked` 至少一条 high。
- [ ] `violations[].value` 只放违规片段（若提供，语义上应非空，≤200 字符），未放整段原文/联系方式；空串由后端归一化为未提供，超长仍拒绝。
- [ ] 评估集全部 case 通过（2+ 正例、2+ 反例）。
- [ ] 导出 DSL 回填 `infra/dify/workflows/fact_audit_v1.dsl.yml`，更新契约 `dsl.status`。
- [ ] 本地 `.env` 填 `DIFY_AUDIT_*`（密钥不发聊天），重启后端/Worker。
- [ ] 运行账本记录 `fact_audit_v1@YYYY-MM-DD` 与每步耗时/错误码。
