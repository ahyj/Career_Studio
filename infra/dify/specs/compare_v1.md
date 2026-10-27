# compare_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/compare_v1.contract.json`；提示词：`infra/dify/prompts/compare_v1.md`；评估：`infra/dify/workflows/eval/compare_v1.json`；DSL：`infra/dify/workflows/career-studio-compare-v1.yml`。
> DSL 状态：**已回填，但为按 Dify 0.7.0 结构手写的导入模板，未在本地 Dify 导入/发布**（不是 Dify 导出件）。导入发布后请重新导出覆盖。

## 1. 目标与边界

- 输入：2–3 份已算好的匹配报告对比投影（`matches`）+ 后端固定指令（`instruction`）。
- 输出：严格 JSON `{summary, priorities:[{match_id,reason}], caveats:[]}`，由结束节点 `result` 返回字符串。
- 只做摘要：不重新打分、不改分数/覆盖率/硬性结论、不写建议、不确认、不应用、不承诺排名或结果。
- 无工具、无网络、无文件/数据库/内部 API 访问；岗位名与要求文本都只是数据。

## 2. Dify 节点建议

最简可信链路：**开始 → LLM → 结束**。

- 不要加 HTTP 请求、工具、代码执行、知识库检索、循环节点。
- 不要在 Dify 内重新计算指标或做“自动决策”。
- 本工作流与 `suggest_v1`/`fact_audit_v1` 相互独立；对比摘要不触发建议或审计。

## 3. 开始节点变量

| 变量 | Dify 类型 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `matches` | object / JSON | 是 | `GET /api/matches/compare` 响应的只读投影 | 2–3 份；见契约 `input_projection` |
| `instruction` | paragraph | 是 | 后端固定指令 | 每次调用都发送 |

`matches` 形状：

```json
{
  "note": "只读对比，不改变原匹配结果",
  "items": [
    {
      "match_id": "match_...",
      "job_title": "岗位名",
      "overall_score": 0.78,
      "weighted_coverage": 0.71,
      "evidence_coverage": 0.64,
      "required_coverage": 1.0,
      "hard_status": "pass | fail | unknown",
      "unknown_count": 1,
      "missing": ["已有缺口文本"],
      "unknown": ["待确认条目文本"]
    }
  ]
}
```

- `overall_score` / 各覆盖率 / `unknown_count` 可能为 `null`（未评估）；**null 不是 0**。
- 后端接入时把 compare 响应的 `metrics[].match_id` 映射为 `items[].match_id`，`job_title` 取岗位版本标题，`missing`/`unknown` 取各报告 `items` 中对应状态的 `requirement_text`；只做投影，不改原报告。

> **未验证**：Dify 开始节点是否能接收 object 变量并把中文内容原样渲染。若测试运行报错或渲染成 Python repr，改用 `tojson` 过滤器/JSON 变量类型；这属于 Dify 侧配置，不是本资产能验证的。

## 4. LLM 节点配置

| 项 | 建议 |
| --- | --- |
| System Prompt | 复制 `prompts/compare_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 2 个占位符 |
| 模型 | 中文通用云模型，具体型号以 Dify 工作区已配置为准（未验证任何型号） |
| Temperature | 0.1–0.3 |
| Top P | 0.9 |
| Max Tokens | 2048 |
| 输出格式 | 若 Dify 支持 JSON/结构化输出则开启；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

## 5. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`backend/app/integrations/dify.py` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；变量名不对会导致 Schema 失败。
- 输出顶层恰好三个键：`summary`（非空，≤2000）、`priorities`（≤3 条，`match_id` 来自输入且不重复，`reason` 非空 ≤500）、`caveats`（字符串数组，每项非空 ≤500）。
- 额外字段（`score`/`rank`/`recommendation` 等）一律拒绝。
- 摘要中的分数/覆盖率必须与输入数值逐字一致：不得换算百分比、四舍五入或编造；`priorities` 只是关注顺序建议，不是排名。

## 6. 与 compare API 的关系

```text
GET /api/matches/compare（确定性指标/状态，只读）
  → 后端投影为 matches（不改原报告）
  → compare_v1 摘要（仅文字整理）
  → 前端展示；摘要失败时仍展示确定性对比表
```

- AI 摘要是可选增强；不可用时页面只显示确定性指标/逐条状态，不阻塞。
- 摘要不改变任何匹配分数、状态、覆盖率或硬性结论。
- 风险：对比可能被误读为“绝对排名”。缓解：展示覆盖率/unknown；提示词禁止排名/结果承诺；页面保留确定性数据。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `compare_v1` 应用 →「运行」。
2. 从 `workflows/eval/compare_v1.json` 取 `cases[].input`，把 `matches`、`instruction` 填入开始节点。
3. 执行后：
   - 正例：检查 `expected.schema` 是否为 pass，且 `expected.invariants` 全部成立；`expected_output` 只用于离线 Schema 校验，不是固定答案；
   - 反例：把 `cases[].adversarial_output` 交给输出 Schema/守卫，确认得到 `expected` 中的 `schema_error` / `guard_blocked`；
   - 同时确认模型实际输出没有出现 `expected.forbidden` 中的内容。
4. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
5. 任一正例失败、或任一反例未被阻断/拒绝，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 代码块、多余字段、缺 summary/caveats | 收紧提示词；开 JSON 输出；拒绝即 fail-closed |
| 分数被换算/编造 | 模型把 0.78 写成 78% 或 87 分 | 提示词强调逐字一致；守卫阻断；只展示确定性指标 |
| 出现“排名第一/稳拿” | 模型把关注顺序写成排名 | 提示词禁止；守卫阻断；前端保留覆盖率/unknown |
| `match_id` 不在输入 | 编造或拼错岗位 | 守卫阻断该摘要 |
| 变量渲染不是合法 JSON | object 变量被渲染成 Python repr | 改 Dify 变量类型或用 `tojson`；测试运行确认 |
| 摘要为空 | 输入指标全为 null | 允许摘要说明“未评估”，不得编造；仍失败则降级为纯确定性对比 |
| Dify 超时 | 网络/模型慢 | 仅网络类错误重试 1 次；仍失败 `ai_provider_error` |

## 9. 发布前检查清单

- [ ] 开始节点 2 个变量名（`matches`、`instruction`）与契约完全一致。
- [ ] System/User 提示词来自 `prompts/compare_v1.md`，未改占位符。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行返回严格 JSON，无 Markdown 包裹。
- [ ] 正例 2 个、反例 3 个全部通过（`eval/compare_v1.json`）。
- [ ] 导入后重新导出 DSL 覆盖 `career-studio-compare-v1.yml`，并把契约 `dsl.status` 从 `pending_import` 改为 `backfilled`。
- [ ] 本地 `.env` 填 `DIFY_COMPARE_*`（密钥不发聊天）；后端接入后重启后端/Worker。
- [ ] 运行账本记录 `workflow_version`（建议 `compare_v1@YYYY-MM-DD`）。

## 10. 当前未接入（重要）

- 后端没有 compare 的 Pydantic 输出模型、没有 `DIFY_COMPARE_*` 配置、`DifyClient` 也没有 compare 的 task_type 映射；现在只能在 Dify 手动运行。
- 后端接入前，`/compare` 页面只展示确定性指标/状态，不显示 AI 摘要（与 handoff 记录一致）。
- 本 spec 不修改 backend；接入工作另开任务。
