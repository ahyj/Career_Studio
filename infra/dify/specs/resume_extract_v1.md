# resume_extract_v1 搭建说明（一页）

> 对应契约：`infra/dify/workflows/resume_extract_v1.contract.json`；提示词：`infra/dify/prompts/resume_extract_v1.md`；评估：`infra/dify/workflows/eval/resume_extract_v1.json`。当前 DSL 状态：**待回填**（`infra/dify/workflows/resume_extract_v1.dsl.yml` 不存在）。

## 0. 状态：可延期，先留契约

- S4-09 明确：如工期紧可后置，但契约先留。
- 后端尚未接入：`DifyClient` 没有 `resume_extract_v1` 映射，`backend/app/schemas` 没有抽取输出模型。
- 本文件只保证“将来要建时不用重新设计”；当前不要求发布，也不要求 smoke。

## 1. 目标与边界

- 输入：已提取的简历纯文本（`file_texts.text` 或用户粘贴）。
- 输出：`items[]` 条目候选 + `unparsed[]` + `warnings[]`。
- 只做结构化：不创作、不改写事实、不生成正式版本、不确认。
- 无工具、无网络、无文件/数据库/内部 API 访问；不做 OCR（V1.1）。

## 2. Dify 节点建议

最简链路：**开始 → LLM → 结束**。

- 不要加 HTTP、工具、代码、知识库、文件读取节点；文件提取已在业务侧完成，Dify 只收文本。
- 长简历（超过上下文）建议在 Dify 外按段落切分，分别调用后按 `source_quote` 合并；`unparsed` 要保留。
- 不要用模型摘要替代原文；不要自动写入 `resume_items`。

## 3. 开始节点变量

| 变量 | Dify 类型建议 | 必填 | 来源 | 备注 |
| --- | --- | --- | --- | --- |
| `file_text` | paragraph | 是 | `file_texts.text` / 用户粘贴 | 发送前用户确认 |
| `schema_version` | text | 是 | 后端常量 | 固定 `resume_items_v1` |
| `existing_items` | array[object] / JSON | 否 | 现有条目 | 仅合并/去重，可空数组 |
| `instruction` | paragraph | 是 | 后端固定指令 | 接入后由 DifyClient 发送 |

## 4. LLM 节点配置

| 项 | 建议 |
| --- | --- |
| System Prompt | 复制 `prompts/resume_extract_v1.md` 的 System 段 |
| User Prompt | 复制同文件 User 段，保留 `{{file_text}}`、`{{existing_items}}`、`{{instruction}}` |
| 模型 | 中文通用云模型（未验证任何型号） |
| Temperature | 0.0–0.2 |
| Top P | 0.8–0.9 |
| Max Tokens | 8192（长简历分段） |
| 输出格式 | 优先 JSON/结构化输出 |
| 记忆/多轮 | 关闭 |

## 5. 结束节点与输出解析

- 结束节点输出名为 **`result`** 的变量（JSON 文本）。
- 当前后端没有对应 Pydantic 模型；评估时按契约 JSON Schema 人工/脚本校验：
  - 顶层恰好 `items` / `unparsed` / `warnings`；
  - 每条 item 的 `kind` 在 8 个枚举内，`source_quote` 是 `file_text` 连续子串；
  - 不出现 `id` / `item_type` / `section` / `position` / `visible`。
- 未来接入时必须：
  - 把输出 `kind` 映射为数据库字段 `item_type`（docs/02 用 kind，`backend/app/models/entities.py` 用 item_type）；
  - 为每个 kind 实现 `data` 的严格 Schema 校验（当前 `backend/app/schemas/common.py::ItemIn` 只要求 `data` 是 dict，未知字段未拒绝）。
- **风险**：在逐 kind Schema 未实现前，`data` 里的自创字段不会被后端拒绝，必须靠提示词 + 人工校对 + 评估夹具。

## 6. 与 A6 的先后关系

```text
resume_extract_v1 输出
  → Schema（未来后端 Pydantic + 逐 kind data Schema）
  → 事实守卫（source_quote 存在、实体/数字/日期来自原文）
  → A6 fact_audit_v1（docs/03 §5.1 要求逐条）
  → 用户逐条校对
  → 创建/更新 draft 条目
```

- 当前 A6 未接入简历抽取；启用前必须用评估夹具 + 人工校对覆盖。
- A6 不可用 → fail-closed，不自动落库；保留原文供手动创建条目。

## 7. 评估用例怎么跑

1. 打开 Dify 的 `resume_extract_v1` 应用 →「运行」。
2. 从 `workflows/eval/resume_extract_v1.json` 取 `cases[].input`，填入 `file_text` / `existing_items` / `instruction`。
3. 正例：检查 `kind`、`source_quote`、`unparsed` 覆盖、无新增实体/日期。
4. 反例：把 `cases[].adversarial_output` 按契约 Schema 校验，确认 `expected.schema_error` / `guard_blocked`。
5. 不比对模型原文；只记录结构、引用、事实不变量。
6. 任一正例失败或反例未阻断，不得标记 `evaluated=true`；本工作流可延期，但一旦启用必须通过。

## 8. 常见失败与降级

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `ai_workflow_unavailable` | 后端尚未映射本 workflow | 当前只在 Dify 手动运行；启用时补代码 |
| 输出非 JSON / Markdown 包裹 | 模型格式不稳 | 开 JSON 输出；收紧提示词；重试 |
| 多余字段（id/item_type/section） | 模型自创字段 | Schema 拒绝；提示词强调 |
| `source_quote` 找不到 | 模型改写/拼接原文 | 视为事实违规；该条阻断；保留原文 |
| 技能列表变项目经验 | 模型扩写 | 提示词明确禁止；评估覆盖；人工校对 |
| 联系方式泄漏 | 模型补全 | 提示词禁止；人工抽检；必要时后端再加过滤 |
| 长简历被截断 | 上下文超限 | 分段抽取；unparsed 保留；不要摘要替代 |
| 全部失败 | Dify 不可用 | 保留原文 + 手动创建条目；不影响上传/编辑 |

## 9. 发布前检查清单（启用时）

- [ ] 开始节点变量名与契约一致。
- [ ] 提示词占位符只使用 `{{file_text}}`、`{{existing_items}}`、`{{instruction}}`。
- [ ] 结束节点输出变量名为 `result`。
- [ ] `kind` → `item_type` 映射方案已确定。
- [ ] 逐 kind 的 `data` Schema 已实现，未知字段拒绝。
- [ ] 评估集全部 case 通过（2+ 正例、2+ 反例）。
- [ ] 导出 DSL 回填 `infra/dify/workflows/resume_extract_v1.dsl.yml`，更新契约 `dsl.status`。
- [ ] 本地 `.env` 增加对应 `DIFY_RESUME_*` 配置（需代码改动；密钥不发聊天）。
