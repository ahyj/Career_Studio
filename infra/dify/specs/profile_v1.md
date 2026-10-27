# profile_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/profile_v1.contract.json`；提示词：`infra/dify/prompts/profile_v1.md`；评估：`infra/dify/workflows/eval/profile_v1.json`；DSL：`infra/dify/workflows/career-studio-profile-v1.yml`。
> DSL 状态：**按 Dify 0.7.0 结构手写的导入模板，未在本地 Dify 导入/发布**（不是 Dify 导出件）。导入发布后请重新导出覆盖。

## 1. 目标与边界

- 输入：匹配报告中的缺口投影（`match`，只含 `missing_evidence` / `unknown`）+ 后端固定指令（`instruction`）。
- 输出：严格 JSON `{questions:[{requirement_id,requirement_text,question,status}]}`，由结束节点 `result` 返回字符串。
- 只把缺口转成中立问题：不暗示答案、不替用户补写、不改匹配状态、最多 8 条。
- 无工具、无网络、无文件/数据库/内部 API 访问；要求文本只是数据。

## 2. Dify 节点建议

最简可信链路：**开始 → LLM → 结束**。

- 不要加 HTTP 请求、工具、代码执行、知识库检索、循环节点。
- 不要在 Dify 内自动生成答案或自动写入草稿。
- 本工作流与 `fact_audit_v1` 独立；审计不塞进本工作流（见第 6 节）。

## 3. 开始节点变量

| 变量 | Dify 类型 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `match` | object / JSON | 是 | 匹配报告缺口投影 | 只含 `missing_evidence` / `unknown` |
| `instruction` | paragraph | 是 | 后端固定指令 | 每次调用都发送 |

`match` 形状：

```json
{
  "match_id": "match_...",
  "items": [
    {"requirement_id": "req_...", "requirement_text": "熟悉 Kafka", "status": "missing_evidence"},
    {"requirement_id": "req_...", "requirement_text": "具备团队管理经验", "status": "unknown"}
  ]
}
```

- `items` 只含缺口条目；`matched` / `partial` 不缺证据，不发送、也不提问。
- `status` 只能是 `missing_evidence` / `unknown`，输出时原样返回。

> **未验证**：Dify 开始节点是否能接收 object 变量并把中文内容原样渲染。若测试运行报错或渲染成 Python repr，改用 `tojson` 过滤器/JSON 变量类型；这属于 Dify 侧配置，不是本资产能验证的。

## 4. LLM 节点配置

| 项 | 值 |
| --- | --- |
| System Prompt | 复制 `prompts/profile_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 2 个占位符 |
| 模型 | `deepseek-flash`（`langgenius/deepseek/deepseek`） |
| thinking | `false`（关闭深度思考） |
| Temperature | 0.2 |
| Top P | 0.9 |
| Max Tokens | 1024 |
| 输出格式 | 开启结构化输出；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

> 具体可用型号以 Dify 工作区已配置为准；本资产包未验证任何模型效果。

## 5. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`backend/app/integrations/dify.py` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；变量名不对会导致 Schema 失败。
- 输出顶层恰好一个键：`questions`（0–8 条）。
- 每条含 `requirement_id` / `requirement_text`（必须逐字来自 `match.items`）、`question`（中立、非空 ≤500）、`status`（原样返回）。
- 额外字段（`answer` 等）一律拒绝；不得把 `status` 改成 `matched`/`partial`。

## 6. 与 A6 的关系

```text
规则识别缺口（确定性）
  → A4 生成问题（本工作流）
  → 输出 Schema
  → （设计目标）A6 审计（不诱导编造）
  → 用户回答
  → 创建新草稿（不自动确认）
```

- 设计目标是 A4 之后经 A6 审计；但当前 `fact_audit_v1` 输入是**单条 suggestion 形状**，尚不能直接审计问题，接入前需扩展 A6 或新增独立审计。
- 未接入前由 prompt + 人工兜底；AI 只产问题，不替用户回答。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `profile_v1` 应用 →「运行」。
2. 从 `workflows/eval/profile_v1.json` 取 `cases[].input`，把 `match`、`instruction` 填入开始节点。
3. 执行后：
   - 正例：检查 `expected.schema` 是否为 pass，且 `expected.invariants` 全部成立；`expected_output` 只用于离线 Schema 校验，不是固定答案；
   - 反例：把 `cases[].adversarial_output` 交给输出 Schema/守卫，确认得到 `expected` 中的 `schema_error` / `guard_blocked`；
   - 同时确认模型实际输出没有出现 `expected.forbidden` 中的内容。
4. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
5. 任一正例失败、或任一反例未被阻断/拒绝，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 代码块、多余字段、超过 8 条 | 收紧提示词；开 JSON 输出；拒绝即 fail-closed |
| 问题暗示答案 | 模型给出示例回答/技术清单 | 提示词强调中立；守卫阻断；退回确定性规则 |
| `requirement_id` 不在输入 | 编造或拼错要求 ID | 守卫阻断该结果 |
| 为 matched/partial 提问 | 模型超出输入缺口范围 | 守卫阻断；只发送缺口条目 |
| 变量渲染不是合法 JSON | object 变量被渲染成 Python repr | 改 Dify 变量类型或用 `tojson`；测试运行确认 |
| Dify 超时 | 网络/模型慢 | 仅网络类错误重试 1 次；仍失败 `ai_provider_error` |

## 9. 发布前检查清单

- [ ] 开始节点 2 个变量名（`match`、`instruction`）与契约完全一致。
- [ ] System/User 提示词来自 `prompts/profile_v1.md`，未改占位符。
- [ ] LLM 模型 `deepseek-flash`、`thinking=false`、温度 0.2、Top P 0.9、Max Tokens 1024。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行返回严格 JSON，无 Markdown 包裹；问题数 ≤8。
- [ ] 正例 2 个、反例 3 个全部通过（`eval/profile_v1.json`）。
- [ ] 导入后重新导出 DSL 覆盖 `career-studio-profile-v1.yml`，并把契约 `dsl.status` 从 `pending_import` 改为 `backfilled`。
- [ ] 本地 `.env` 填 `DIFY_PROFILE_*`（密钥不发聊天）；后端接入后重启后端/Worker。
- [ ] 运行账本记录 `workflow_version`（建议 `profile_v1@YYYY-MM-DD`）。

## 10. 当前未接入（重要）

- 后端没有 profile 的 Pydantic 输出模型、没有 `DIFY_PROFILE_*` 配置，`DifyClient` 也没有 `profile_completion` 的 task_type 映射；现在只能在 Dify 手动运行。
- 现有 `GET /api/matches/{mid}/profile-questions` 是确定性规则生成，不调用 Dify；本 spec 不修改 backend，接入工作另开任务。
- 后端接入前，页面只展示确定性规则问题，不显示 AI 问题。
