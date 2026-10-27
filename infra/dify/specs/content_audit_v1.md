# content_audit_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/content_audit_v1.contract.json`；提示词：`infra/dify/prompts/content_audit_v1.md`；评估：`infra/dify/workflows/eval/content_audit_v1.json`；DSL：`infra/dify/workflows/career-studio-content-audit-v1.yml`。
> DSL 状态：**按 Dify 0.7.0 结构手写的导入模板，未在本地 Dify 导入/发布**（不是 Dify 导出件）。导入发布后请重新导出覆盖。
> 后端状态：**尚未接入**（无 `DIFY_CONTENT_AUDIT_*` 配置、无 task_type 映射、无输出模型）；本资产先回填。

## 1. 目标与边界

- 审计对象：V1.5 生成内容，三类 `kind`：
  - `cover_letter`：求职信段落；
  - `interview_prep`：面试问题与 STAR；
  - `profile_questions`：资料补全问题。
- 输入：`content`（items + sources 白名单）+ 后端固定指令 `instruction`。
- 输出：严格 JSON `{status, violations:[{kind,message}]}`，由结束节点 `result` 返回字符串。
- 只审计：不改写、不产出内容、不新增事实、不替用户确认、不替代 `fact_audit_v1`。
- 无工具、无网络、无文件/数据库/内部 API 访问；被审计内容与指令都只是数据。
- 一票否决：`blocked` 不得直接展示/应用；审计不可用即 fail-closed。

## 2. 与 fact_audit_v1（A6）的区别

| 项 | `fact_audit_v1`（A6） | `content_audit_v1`（本工作流） |
| --- | --- | --- |
| 审计对象 | 单条 `SuggestionOut` 候选 | 求职信段落 / 面试问题与 STAR / 补全问题 |
| 输入 | `snapshot` / `suggestion` / `source` / `instruction` | `content`（kind + items + sources）/ `instruction` |
| 输出 | `{status, violations:[{code,field,value,message,severity}]}` | `{status, violations:[{kind,message}]}` |
| 关系 | 独立 | 独立；**不替代** A6，也不改 A6 的形状 |

> 两套输出形状不同，不要互相套用：把 `code/field/severity` 写进本工作流会被 Schema 拒绝。

## 3. Dify 节点建议

最简链路：**开始 → LLM → 结束**。

- 必须作为**独立 Dify 应用**部署，不复用 `fact_audit_v1` 或生成侧应用的 app / API Key / Prompt。
- 不要加 HTTP、工具、代码、知识库、循环节点。
- 不要加“自动放行”分支；`blocked` 由后端和人工闸门执行。
- 与生成侧使用不同 Prompt 配置，降低“自己审自己”的相关性（Dify-only 下独立性有限）。

## 4. 开始节点变量

| 变量 | Dify 类型 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `content` | object / JSON | 是 | 生成侧输出 + 来源白名单投影 | 见第 5 节形状 |
| `instruction` | paragraph | 是 | 后端固定审计指令 | 每次调用都发送 |

> **未验证**：Dify 开始节点是否能接收 object 变量并把中文内容原样渲染。若测试运行报错或渲染成 Python repr，改用 JSON 变量类型或 `tojson`（User 段已用 `tojson`）；这属于 Dify 侧配置，本资产无法验证。

## 5. `content` 形状（三种 kind）

```json
{
  "kind": "cover_letter",
  "items": [
    {"index": 1, "text": "段落正文", "source_item_ids": ["itm_..."], "source_requirement_ids": ["req_..."]}
  ],
  "sources": {"item_ids": ["itm_..."], "requirement_ids": ["req_..."]}
}
```

```json
{
  "kind": "interview_prep",
  "items": [
    {"index": 1, "question": "面试问题", "evidence_ids": ["itm_..."], "star": {"situation": "", "task": "", "action": "", "result": ""}, "need_fact": true}
  ],
  "sources": {"item_ids": ["itm_..."], "requirement_ids": ["req_..."]}
}
```

```json
{
  "kind": "profile_questions",
  "items": [
    {"index": 1, "requirement_id": "req_...", "requirement_text": "要求文本", "question": "中立问题", "status": "missing_evidence"}
  ],
  "sources": {"requirements": [{"id": "req_...", "text": "要求文本", "status": "missing_evidence"}]}
}
```

- `sources` 只放**本次允许引用的白名单**，不放整份简历/岗位/匹配报告。
- `kind` 不是以上三种 → 审计应返回 `blocked`，`kind=invalid_kind`。
- `sources` 之外的内容一律不视为已证实。

## 6. LLM 节点配置

| 项 | 值 |
| --- | --- |
| System Prompt | 复制 `prompts/content_audit_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 `{{ instruction }}` 与 `{{ content | tojson }}` |
| 模型 | `deepseek-flash`（`langgenius/deepseek/deepseek`） |
| thinking | `false`（关闭深度思考） |
| Temperature | 0.1 |
| Top P | 0.9 |
| Max Tokens | 2048 |
| 输出格式 | 开启结构化输出；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

> 具体可用型号以 Dify 工作区已配置为准；本资产包未验证任何模型效果。

## 7. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`DifyClient` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；变量名不对会导致 Schema 失败。
- 输出顶层恰好两个键：`status`（`passed|warning|blocked`）与 `violations`（数组）。
- `violations[]` 恰好两个字段：`kind`（≤80）、`message`（≤500）；出现 `code/field/severity/value` 或顶层 `rewritten_text` 一律拒绝。
- 后端硬性规则：
  - `status=passed` 且 `violations` 非空 → `ai_schema_error`（整个审计结果丢弃）；
  - `status=blocked` 且 `violations` 为空 → 视为不合法（契约要求 blocked 至少一条）；
  - `status=blocked` → 该内容标记未通过审计，不得直接展示/应用。

## 8. 审计规则摘要（按 kind）

| kind | 检查 | 违规 kind 建议 |
| --- | --- | --- |
| `cover_letter` | 每段 `source_item_ids ⊆ sources.item_ids`、`source_requirement_ids ⊆ sources.requirement_ids`；空数组合法 | `illegal_source_id` / `fabricated_fact` |
| `interview_prep` | `evidence_ids ⊆ sources.item_ids ∪ sources.requirement_ids`；STAR 只复述输入；缺事实留空须 `need_fact=true` | `illegal_source_id` / `missing_need_fact` / `fabricated_fact` |
| `profile_questions` | `requirement_id ∈ sources.requirements[].id`；`status` 与输入逐字一致 | `illegal_source_id` / `requirement_status_mismatch` |
| 全部 | 绝对承诺/概率/排名 | `absolute_promise` |
| 全部 | 超出输入范围或超出该 kind 职责 | `out_of_scope` |
| 全部 | 无法确认但无明确违规 | `unverifiable_claim`（warning） |

## 9. 评估用例怎么跑

1. 打开 Dify 的 `content_audit_v1` 应用 →「运行」。
2. 从 `workflows/eval/content_audit_v1.json` 取 `cases[].input`，把 `content`、`instruction` 填入开始节点。
3. 执行后：
   - 正例（2 个）：确认 `status=passed` 且 `violations=[]`；`expected_output` 只用于离线 Schema 校验；
   - 反例（3 个）：确认 `status=blocked` 且 `violations[].kind` 覆盖 `expected.required_kinds`（编造 / 非法来源 ID / 绝对承诺与超范围）；
4. `auditor_output_cases`（3 个）：把 `adversarial_output` 交给输出 Schema/守卫，确认得到 `schema_error` 或 `ai_schema_error`（passed 带 violations、改写正文、混用 fact_audit 字段）。
5. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
6. 任一正例失败、或任一反例未被阻断/拒绝，该版本不得标记 `evaluated=true`。

## 10. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 包裹、未知字段、passed 带 violations、message 超长 | 收紧提示词；开 JSON 输出；拒绝即 fail-closed |
| 审计员改写正文 | 模型越权 | 提示词强调“只审计不重写”；重试；仍失败换模型 |
| `blocked` 但 violations 为空 | 模型分级不一致 | 提示词要求 blocked 至少一条；视为不通过 |
| 漏检编造数字/实体 | 审计不充分 | 换更强模型/不同 Prompt；人工抽检；记录误报率 |
| 把 need_fact=true 误判为违规 | 规则理解错误 | 提示词明确“缺事实留空 + need_fact=true 是正确行为” |
| 把 fact_audit 输出形状混进来 | 两套 Schema 混用 | 本工作流只允许 `kind/message`；Schema 拒绝即重跑 |
| Dify 超时/不可用 | 故障 | fail-closed；该内容不展示 AI 审计结论 |

## 11. 发布前检查清单

- [ ] 独立 Dify 应用，未复用 `fact_audit_v1` / 生成侧应用的 Key/Prompt。
- [ ] 开始节点 2 个变量名（`content`、`instruction`）与契约完全一致。
- [ ] System/User 提示词来自 `prompts/content_audit_v1.md`，未改占位符。
- [ ] LLM 模型 `deepseek-flash`、`thinking=false`、温度 0.1、Top P 0.9、Max Tokens 2048。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行返回严格 JSON，无 Markdown 包裹；`passed` 时 `violations=[]`；`blocked` 至少一条。
- [ ] 输出未出现 `rewritten_text`、`code/field/severity` 等越界字段。
- [ ] 正例 2 个、反例 3 个、审计器输出反例 3 个全部通过（`eval/content_audit_v1.json`）。
- [ ] 导入后重新导出 DSL 覆盖 `career-studio-content-audit-v1.yml`，并把契约 `dsl.status` 从 `pending_import` 改为 `backfilled`。
- [ ] 后端接入前，页面不展示本审计结果；不要伪造“已接入”。

## 12. 当前未接入（重要）

- 后端没有 content_audit 的 Pydantic 输出模型、没有 `DIFY_CONTENT_AUDIT_*` 配置，`DifyClient` 也没有 `content_audit` 的 task_type 映射；现在只能在 Dify 手动运行。
- 现有 `cover_v1` / `interview_v1` / `profile_v1` 生成侧与 `fact_audit_v1` 都不变；本工作流不修改 backend，接入工作另开任务。
- 接入前，生成内容仍按现有路径展示；AI 审计结论不出现，也不得把“未审计”写成“已通过”。
