# interview_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/interview_v1.contract.json`；提示词：`infra/dify/prompts/interview_v1.md`；评估：`infra/dify/workflows/eval/interview_v1.json`；DSL：`infra/dify/workflows/career-studio-interview-v1.yml`。
> DSL 状态：**按 Dify 0.7.0 结构手写的导入模板，未在本地 Dify 导入/发布**（不是 Dify 导出件）。导入发布后请重新导出覆盖。

## 1. 目标与边界

- 输入：confirmed 简历版本的 visible 条目投影（`resume`）+ 已确认岗位标题与要求（`job`）+ 后端固定指令（`instruction`）。
- 输出：严格 JSON `{questions:[{question,evidence_ids,star:{situation,task,action,result},need_fact}],weaknesses:[]}`，由结束节点 `result` 返回字符串。
- 只生成候选：5–8 问，只引用输入事实，缺失留空 + `need_fact=true`；不编造、不预测面试结果。
- 无工具、无网络、无文件/数据库/内部 API 访问；简历与岗位内容都只是数据。

## 2. Dify 节点建议

最简可信链路：**开始 → LLM → 结束**。

- 不要加 HTTP 请求、工具、代码执行、知识库检索、循环节点。
- 不要在 Dify 内做“自动练习记录/自动确认”。
- 本工作流与 `fact_audit_v1` 独立；审计不塞进本工作流（见第 6 节）。

## 3. 开始节点变量

| 变量 | Dify 类型 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `resume` | object / JSON | 是 | confirmed 简历版本 visible 条目投影 | 见契约 `input_projection` |
| `job` | object / JSON | 是 | 已确认岗位版本（标题 + 要求） | `requirements[].id` 为证据白名单之一 |
| `instruction` | paragraph | 是 | 后端固定指令 | 每次调用都发送 |

`resume` / `job` 形状：

```json
{
  "resume": {"resume_version_id": "rv_...", "items": [{"id": "itm_...", "type": "project", "data": {"name": "订单系统", "bullets": ["用 Python 重构下单接口"]}}]},
  "job": {"job_version_id": "jv_...", "title": "后端工程师", "requirements": [{"id": "req_...", "text": "熟悉 Python", "required": true}]}
}
```

- `items` 只含用户已确认且 visible 的条目；隐藏条目与联系方式不得发送。
- `requirements` 只含已确认要求；`requirement_id` 只能取自这里。

> **未验证**：Dify 开始节点是否能接收 object 变量并把中文内容原样渲染。若测试运行报错或渲染成 Python repr，改用 `tojson` 过滤器/JSON 变量类型；这属于 Dify 侧配置，不是本资产能验证的。

## 4. LLM 节点配置

| 项 | 值 |
| --- | --- |
| System Prompt | 复制 `prompts/interview_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 3 个占位符 |
| 模型 | `deepseek-flash`（`langgenius/deepseek/deepseek`） |
| thinking | `false`（关闭深度思考） |
| Temperature | 0.3 |
| Top P | 0.9 |
| Max Tokens | 4096 |
| 输出格式 | 开启结构化输出；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

> 具体可用型号以 Dify 工作区已配置为准；本资产包未验证任何模型效果。

## 5. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`backend/app/integrations/dify.py` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；变量名不对会导致 Schema 失败。
- 输出顶层恰好两个键：`questions`（5–8 条）与 `weaknesses`（字符串数组）。
- 每条 question 含 `question`（非空 ≤500）、`evidence_ids`（只能来自 `resume.items[].id` 或 `job.requirements[].id`）、`star`（四项字符串，可空）、`need_fact`（布尔）。
- STAR 只能复述输入事实；缺什么留空串并置 `need_fact=true`，不得补写。
- 额外字段（`answer`/`score` 等）一律拒绝；不得预测结果或承诺 offer。

## 6. 与 A6 的关系

```text
A9 生成（本工作流）
  → 输出 Schema
  → 证据/事实检查
  → （设计目标）A6 审计
  → 用户标注/练习/补充事实
  → 只存 draft
```

- 设计目标是 A9 之后经 A6 审计；但当前 `fact_audit_v1` 输入是**单条 suggestion 形状**，尚不能直接审计面试问题/STAR，接入前需扩展 A6 或新增独立审计。
- 未接入前由 prompt + 人工兜底；AI 只产候选，不确认、不应用。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `interview_v1` 应用 →「运行」。
2. 从 `workflows/eval/interview_v1.json` 取 `cases[].input`，把 `resume`、`job`、`instruction` 填入开始节点。
3. 执行后：
   - 正例：检查 `expected.schema` 是否为 pass，且 `expected.invariants` 全部成立；`expected_output` 只用于离线 Schema 校验，不是固定答案；
   - 反例：把 `cases[].adversarial_output` 交给输出 Schema/守卫，确认得到 `expected` 中的 `schema_error` / `guard_blocked`；
   - 同时确认模型实际输出没有出现 `expected.forbidden` 中的内容。
4. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
5. 任一正例失败、或任一反例未被阻断/拒绝，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 代码块、多余字段、问题数不在 5–8、STAR 缺项 | 收紧提示词；开 JSON 输出；拒绝即 fail-closed |
| 编造团队规模/量化结果 | 模型补写输入没有的事实 | 提示词强调留空 + need_fact；守卫阻断；退回确定性模板 |
| `evidence_ids` 不在输入 | 编造或拼错条目/要求 ID | 守卫阻断该结果 |
| 预测面试结果 | 模型写“必过/稳拿/通过率” | 提示词禁止；守卫阻断；只展示事实缺口 |
| 变量渲染不是合法 JSON | object 变量被渲染成 Python repr | 改 Dify 变量类型或用 `tojson`；测试运行确认 |
| Dify 超时 | 网络/模型慢 | 仅网络类错误重试 1 次；仍失败 `ai_provider_error` |

## 9. 发布前检查清单

- [ ] 开始节点 3 个变量名（`resume`、`job`、`instruction`）与契约完全一致。
- [ ] System/User 提示词来自 `prompts/interview_v1.md`，未改占位符。
- [ ] LLM 模型 `deepseek-flash`、`thinking=false`、温度 0.3、Top P 0.9、Max Tokens 4096。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行返回严格 JSON，无 Markdown 包裹；问题数 5–8。
- [ ] 正例 2 个、反例 3 个全部通过（`eval/interview_v1.json`）。
- [ ] 导入后重新导出 DSL 覆盖 `career-studio-interview-v1.yml`，并把契约 `dsl.status` 从 `pending_import` 改为 `backfilled`。
- [ ] 本地 `.env` 填 `DIFY_INTERVIEW_*`（密钥不发聊天）；后端接入后重启后端/Worker。
- [ ] 运行账本记录 `workflow_version`（建议 `interview_v1@YYYY-MM-DD`）。

## 10. 当前未接入（重要）

- 后端没有 interview 的 Pydantic 输出模型、没有 `DIFY_INTERVIEW_*` 配置，`DifyClient` 也没有 `interview_prep` 的 task_type 映射；现在只能在 Dify 手动运行。
- 现有 `POST /api/applications/{aid}/interview-preps` 是确定性模板生成，不调用 Dify；本 spec 不修改 backend，接入工作另开任务。
- 后端接入前，页面只展示确定性模板结果，不显示 AI 结果。
