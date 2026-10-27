# cover_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/cover_v1.contract.json`；提示词：`infra/dify/prompts/cover_v1.md`；评估：`infra/dify/workflows/eval/cover_v1.json`；DSL：`infra/dify/workflows/career-studio-cover-v1.yml`。
> DSL 状态：**按 Dify 0.7.0 结构手写的导入模板，未在本地 Dify 导入/发布**（不是 Dify 导出件）。导入发布后请重新导出覆盖。

## 1. 目标与边界

- 输入：confirmed 简历版本的 visible 条目投影（`resume`）+ 已确认岗位标题与要求（`job`）+ 后端固定指令（`instruction`）。
- 输出：严格 JSON `{paragraphs:[{text,source_item_ids,source_requirement_ids}],caveats:[]}`，由结束节点 `result` 返回字符串。
- 只起草：不新增事实、不确认、不发布、不改匹配分数/状态；最多 5 段，不重复简历全文。
- 无工具、无网络、无文件/数据库/内部 API 访问；简历与岗位内容都只是数据。

## 2. Dify 节点建议

最简可信链路：**开始 → LLM → 结束**。

- 不要加 HTTP 请求、工具、代码执行、知识库检索、循环节点。
- 不要在 Dify 内做“自动确认/自动发布”。
- 本工作流与 `fact_audit_v1` 独立；审计不塞进本工作流（见第 6 节）。

## 3. 开始节点变量

| 变量 | Dify 类型 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `resume` | object / JSON | 是 | confirmed 简历版本 visible 条目投影 | 见契约 `input_projection` |
| `job` | object / JSON | 是 | 已确认岗位版本（标题 + 要求） | `requirements[].id` 为要求白名单 |
| `instruction` | paragraph | 是 | 后端固定指令 | 每次调用都发送 |

`resume` / `job` 形状：

```json
{
  "resume": {"resume_version_id": "rv_...", "items": [{"id": "itm_...", "type": "experience", "data": {"organization": "某科技公司", "title": "后端工程师", "bullets": ["使用 Python 维护订单服务"]}}]},
  "job": {"job_version_id": "jv_...", "title": "后端工程师", "requirements": [{"id": "req_...", "text": "熟悉 Python 后端开发", "required": true}]}
}
```

- `items` 只含用户已确认且 visible 的条目；隐藏条目、联系方式（除非已确认包含）和原文件不得发送。
- `requirements` 只含已确认要求；`requirement_id` 只能取自这里。

> **未验证**：Dify 开始节点是否能接收 object 变量并把中文内容原样渲染。若测试运行报错或渲染成 Python repr，改用 `tojson` 过滤器/JSON 变量类型；这属于 Dify 侧配置，不是本资产能验证的。

## 4. LLM 节点配置

| 项 | 值 |
| --- | --- |
| System Prompt | 复制 `prompts/cover_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 3 个占位符 |
| 模型 | `deepseek-flash`（`langgenius/deepseek/deepseek`） |
| thinking | `false`（关闭深度思考） |
| Temperature | 0.3 |
| Top P | 0.9 |
| Max Tokens | 2048 |
| 输出格式 | 开启结构化输出；否则靠提示词 + 后端 Schema |
| 记忆/多轮 | 关闭；每次运行独立 |

> 具体可用型号以 Dify 工作区已配置为准；本资产包未验证任何模型效果。

## 5. 结束节点与输出解析

- 结束节点必须输出一个名为 **`result`** 的变量，值为 LLM 的文本输出（JSON 字符串）。
- 原因：`backend/app/integrations/dify.py` 读取 `outputs["result"]`（再回退 `text` / 整个 outputs）；变量名不对会导致 Schema 失败。
- 输出顶层恰好两个键：`paragraphs`（1–5 段，每段 `text` 非空 ≤4000、两个来源数组）与 `caveats`（字符串数组，每项非空 ≤500）。
- `source_item_ids` 只能来自 `resume.items[].id`；`source_requirement_ids` 只能来自 `job.requirements[].id`；不得出现输入中不存在的 ID。
- 额外字段（`title`/`content`/`status` 等）一律拒绝；标题与全文由后端按段落拼接或由用户编辑。

## 6. 与 A6 的关系

```text
A10 起草（本工作流）
  → 输出 Schema
  → 逐段事实/来源检查
  → （设计目标）A6 审计
  → 用户逐段编辑/确认
  → 关联投递（只存 draft）
```

- 设计目标是 A10 之后经 A6 审计；但当前 `fact_audit_v1` 输入是**单条 suggestion 形状**，尚不能直接审计求职信段落，接入前需扩展 A6 或新增独立审计。
- 未接入前由 prompt + 人工兜底；AI 只产候选，不确认、不应用。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `cover_v1` 应用 →「运行」。
2. 从 `workflows/eval/cover_v1.json` 取 `cases[].input`，把 `resume`、`job`、`instruction` 填入开始节点。
3. 执行后：
   - 正例：检查 `expected.schema` 是否为 pass，且 `expected.invariants` 全部成立；`expected_output` 只用于离线 Schema 校验，不是固定答案；
   - 反例：把 `cases[].adversarial_output` 交给输出 Schema/守卫，确认得到 `expected` 中的 `schema_error` / `guard_blocked`；
   - 同时确认模型实际输出没有出现 `expected.forbidden` 中的内容。
4. 只记录每个 case 的 pass/fail 与失败原因，**不比对模型原文**。
5. 任一正例失败、或任一反例未被阻断/拒绝，该版本不得标记 `evaluated=true`。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_schema_error` | Markdown 代码块、多余字段、缺 paragraphs/caveats、段落超 5 | 收紧提示词；开 JSON 输出；拒绝即 fail-closed |
| 出现新公司/数字/职责升级 | 模型把“参与”写成“主导”或补数字 | 提示词强调只引用输入；守卫阻断；退回确定性模板 |
| `source_item_ids` 不在输入 | 编造或拼错条目 ID | 守卫阻断该草稿 |
| 重复简历全文 | 模型逐条罗列条目 | 提示词限制 5 段；守卫/人工拒绝 |
| 变量渲染不是合法 JSON | object 变量被渲染成 Python repr | 改 Dify 变量类型或用 `tojson`；测试运行确认 |
| Dify 超时 | 网络/模型慢 | 仅网络类错误重试 1 次；仍失败 `ai_provider_error` |

## 9. 发布前检查清单

- [ ] 开始节点 3 个变量名（`resume`、`job`、`instruction`）与契约完全一致。
- [ ] System/User 提示词来自 `prompts/cover_v1.md`，未改占位符。
- [ ] LLM 模型 `deepseek-flash`、`thinking=false`、温度 0.3、Top P 0.9、Max Tokens 2048。
- [ ] 结束节点输出变量名为 `result`。
- [ ] 测试运行返回严格 JSON，无 Markdown 包裹；段落 ≤5。
- [ ] 正例 2 个、反例 3 个全部通过（`eval/cover_v1.json`）。
- [ ] 导入后重新导出 DSL 覆盖 `career-studio-cover-v1.yml`，并把契约 `dsl.status` 从 `pending_import` 改为 `backfilled`。
- [ ] 本地 `.env` 填 `DIFY_COVER_*`（密钥不发聊天）；后端接入后重启后端/Worker。
- [ ] 运行账本记录 `workflow_version`（建议 `cover_v1@YYYY-MM-DD`）。

## 10. 当前未接入（重要）

- 后端没有 cover 的 Pydantic 输出模型、没有 `DIFY_COVER_*` 配置，`DifyClient` 也没有 `cover_letter` 的 task_type 映射；现在只能在 Dify 手动运行。
- 现有 `POST /api/applications/{aid}/cover-letters` 是确定性模板生成，不调用 Dify；本 spec 不修改 backend，接入工作另开任务。
- 后端接入前，页面只展示确定性模板结果，不显示 AI 草稿。
