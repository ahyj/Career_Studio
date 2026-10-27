# Career Studio · Dify 工作流资产包

> 目录：`infra/dify/`。本目录只放“用户可在 Dify 里照着搭建、发布、评估”的资产；**不包含**后端代码、前端代码或数据库迁移。DSL 除 `career-studio-compare-v1.yml`、`career-studio-cover-v1.yml`、`career-studio-interview-v1.yml`、`career-studio-profile-v1.yml`、`career-studio-content-audit-v1.yml`（手写导入模板，已标注）外，均为从 Dify 导出的真实文件（用户提供），不是手写伪造。
>
> 当前状态（2026-10-27）：
> - 未调用真实 Dify / 云模型；未写入任何密钥、真实简历或真实 JD 正文。
> - 已回填 **WF-04 `career-studio-suggest-v1.yml`**、**A6 `career-studio-fact-audit-v1.yml`**、**WF-02 `career-studio-jd-extract-v1.yml`** 三份导出 DSL；新增 **FUT-04 `career-studio-compare-v1.yml`**（按 Dify 0.7.0 结构手写的导入模板，**未导入 / 未发布 / 未配置 Key**）；`resume_extract_v1` 的 DSL 仍待回填（可延期）。
> - `compare_v1`（AI 对比摘要）资产已回填（契约/提示词/spec/eval/DSL 模板），**后端已接入** `/api/matches/compare-summary` 与 `DIFY_COMPARE_*`；用户仍需在本地 Dify 导入并发布、配置 Key 后才真正可用（见 5.2 / 8.5 / 9.12）。
> - 新增 V1.5 三套资产：`cover_v1`（FUT-11 求职信）、`interview_v1`（FUT-12 面试准备）、`profile_v1`（FUT-13 资料补全），各含 contract / prompt / spec / eval / DSL。三份 DSL 均为**按 Dify 0.7.0 结构手写的导入模板，未导入 / 未发布 / 未配置 Key；后端已接（可选 Dify，未配置或失败回退确定性生成）**。
> - 新增 **内容审计 `content_audit_v1`**（contract / prompt / spec / eval / DSL）：审计求职信段落、面试问题/STAR、资料补全问题是否编造、引用非法来源 ID、绝对承诺/排名、超范围；**不替代 `fact_audit_v1`（A6）**。DSL 为**按 Dify 0.7.0 结构手写的导入模板，未导入 / 未发布 / 未配置 Key；后端尚未接入（资产先回填）**。
> - `suggest_v1`、`fact_audit_v1`、`jd_extract_v1`、`compare_v1` 的后端调用路径已在 `backend/app/integrations/dify.py` 映射；`resume_extract_v1` 仍未接后端。
> - `suggest_v1`/`fact_audit_v1` 契约已按 docs/03 §10.2 与 P1-6/P1-6b2 后端 Schema 校正（suggestion_type=none、question rationale 可选、audit value 可选；`value`/`rationale` 的空串由后端归一化为未提供）。
> - **真实 smoke 尚未执行**：需要 Dify 应用 API Key/版本/发布/评估状态；WF-04 可以导入并发布，但后端一次 suggest 运行还会调用 A6，缺少 `fact_audit_v1` 会 fail-closed。

---

## 1. 目录说明

```text
infra/dify/
├── README.md                         # 本文件：搭建、发布、评估、回填、smoke
├── prompts/                          # system + user 提示词模板（中文，含变量表）
│   ├── suggest_v1.md
│   ├── compare_v1.md
│   ├── fact_audit_v1.md
│   ├── content_audit_v1.md
│   ├── jd_extract_v1.md
│   ├── cover_v1.md
│   ├── interview_v1.md
│   ├── profile_v1.md
│   └── resume_extract_v1.md
├── specs/                            # 每个工作流一页搭建说明（节点/变量/解析/降级）
│   ├── suggest_v1.md
│   ├── compare_v1.md
│   ├── fact_audit_v1.md
│   ├── content_audit_v1.md
│   ├── jd_extract_v1.md
│   ├── cover_v1.md
│   ├── interview_v1.md
│   ├── profile_v1.md
│   └── resume_extract_v1.md
└── workflows/
    ├── suggest_v1.contract.json      # 输入/输出 Schema/错误码/边界
    ├── compare_v1.contract.json
    ├── fact_audit_v1.contract.json
    ├── content_audit_v1.contract.json
    ├── jd_extract_v1.contract.json
    ├── cover_v1.contract.json
    ├── interview_v1.contract.json
    ├── profile_v1.contract.json
    ├── resume_extract_v1.contract.json
    ├── career-studio-suggest-v1.yml      # WF-04 已回填（Dify 导出）
    ├── career-studio-fact-audit-v1.yml   # A6 已回填（Dify 导出）
    ├── career-studio-jd-extract-v1.yml   # WF-02 已回填（Dify 导出；后端未接入）
    ├── career-studio-compare-v1.yml      # FUT-04 手写导入模板（未导入/未发布；后端已接入）
    ├── career-studio-cover-v1.yml        # FUT-11 手写导入模板（未导入/未发布；后端已接）
    ├── career-studio-interview-v1.yml    # FUT-12 手写导入模板（未导入/未发布；后端已接）
    ├── career-studio-profile-v1.yml      # FUT-13 手写导入模板（未导入/未发布；后端已接）
    ├── career-studio-content-audit-v1.yml # A6-CONTENT 手写导入模板（未导入/未发布；后端未接入）
    ├── resume_extract_v1.dsl.yml     # 待回填（当前不存在；可延期）
    └── eval/                         # 评估夹具：每条 workflow ≥2 正例 + ≥2 反例
        ├── suggest_v1.json
        ├── compare_v1.json
        ├── fact_audit_v1.json
        ├── content_audit_v1.json
        ├── jd_extract_v1.json
        ├── cover_v1.json
        ├── interview_v1.json
        ├── profile_v1.json
        └── resume_extract_v1.json
```

命名约定：

- 工作流名：`<task>_v1`，如 `suggest_v1`；破坏性变更才升 `_v2`。
- 运行版本串：`<workflow>@YYYY-MM-DD`，如 `suggest_v1@2026-10-23`；写入 `ai_runs.workflow_version` / `ai_run_steps.workflow_version`。
- 契约版本：`contract_version` 独立于 workflow 版本；`suggest_v1`/`fact_audit_v1` 已从 v1（初版）→ v2（补齐结构）→ v3（按 docs/03 §10.2 对齐 P1-6：none、question rationale 可选、audit value 可选；P1-6b2 起空串归一化为未提供），不改 workflow 名。

---

## 2. 工作流清单

| 编号 | workflow | task_type | MVP 状态 | 后端调用 | 契约 | Prompt | Spec | Eval | DSL |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| WF-04 | `suggest_v1` | `suggest` | **必须** | 已映射（`DifyClient`） | ✅ v3 | ✅ | ✅ | ✅ 4 正/5 反 | ✅ `career-studio-suggest-v1.yml` |
| A6 | `fact_audit_v1` | `audit` | **必须** | 已映射（独立调用） | ✅ v3 | ✅ | ✅ | ✅ 4 正/6 反 | ✅ `career-studio-fact-audit-v1.yml` |
| A6-CONTENT | `content_audit_v1` | `content_audit`（暂定） | **V1.5 内容审计（可选）** | **未接入** | ✅ v1 | ✅ | ✅ | ✅ 2 正/3 反 + 3 审计器输出反例 | ⚠️ `career-studio-content-audit-v1.yml`（手写模板，未导入/未发布） |
| WF-02 | `jd_extract_v1` | `extract_requirements` | **必须** | **未接入** | ✅ v1 | ✅ | ✅ | ✅ 2 正/5 反 | ✅ `career-studio-jd-extract-v1.yml`（未接后端） |
| FUT-04 | `compare_v1` | `compare_summary` | **可选（V1.1）** | **已接入，未发布** | ✅ v1 | ✅ | ✅ | ✅ 2 正/3 反 | ⚠️ `career-studio-compare-v1.yml`（手写模板，未导入/未发布） |
| FUT-11 | `cover_v1` | `cover_letter` | **V1.5** | **已接入，未发布** | ✅ v1 | ✅ | ✅ | ✅ 2 正/3 反 | ⚠️ `career-studio-cover-v1.yml`（手写模板，未导入/未发布） |
| FUT-12 | `interview_v1` | `interview_prep` | **V1.5** | **已接入，未发布** | ✅ v1 | ✅ | ✅ | ✅ 2 正/3 反 | ⚠️ `career-studio-interview-v1.yml`（手写模板，未导入/未发布） |
| FUT-13 | `profile_v1` | `profile_completion`（暂定） | **V1.5** | **已接入，未发布** | ✅ v1 | ✅ | ✅ | ✅ 2 正/3 反 | ⚠️ `career-studio-profile-v1.yml`（手写模板，未导入/未发布） |
| WF-01 | `resume_extract_v1` | `extract_resume` | **可延期，先留契约** | **未接入** | ✅ v1 | ✅ | ✅ | ✅ 2 正/4 反 | 待回填（可延期） |

> “必须”指 docs/04 的 Step 4 范围；“可延期”依据 S4-09。`resume_extract_v1` 当前只冻结契约，不要求发布或 smoke。
> `compare_v1` 是 docs/05 §3.4 的 FUT-04 可选 AI 摘要，**不属于 MVP**；资产已写好，后端已接入，但未在 Dify 导入/发布、未配置 Key，页面当前只展示确定性对比指标。
> `cover_v1` / `interview_v1` / `profile_v1` 是 docs/05 §4.2–4.4 的 V1.5 工作流，**不属于 MVP**；三套资产为手写导入模板，**未导入 / 未发布 / 未配置 Key**，后端已接（可选 Dify；未配置/失败回退确定性模板）。
> `content_audit_v1` 是上述三条生成内容的**审计扩展**，用于审计求职信段落、面试问题/STAR、资料补全问题；它**不替代** `fact_audit_v1`（A6），两者输入/输出形状不同。当前为手写导入模板，**未导入 / 未发布 / 未配置 Key，后端尚未接入**；`task_type=content_audit` 为暂定名，接入前需与 Lead 确认。

---

## 3. 输入 / 输出摘要

### 3.1 `suggest_v1`（WF-04）

**输入**（与 `DifyClient` 实际发送的 5 个键一致）：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `snapshot` | object | 是 | `ai_preparations.scope`（A0 快照） |
| `items` | array\<object\> | 是 | `scope.included`（用户勾选且 visible） |
| `job` | object \| null | 否 | `scope.job`（已确认岗位要求 + 匹配状态） |
| `match_id` | string \| null | 否 | `scope.match_id` |
| `instruction` | string | 是 | 后端固定守卫指令 |

**输出**：`SuggestionOutput` 严格 JSON：

```json
{
  "suggestions": [
    {
      "item_id": "itm_...",
      "field": "text",
      "requirement_id": "req_...",
      "suggestion_type": "rewrite | add_fact | reorder | summary | none",
      "before_text": "必须与快照字段完全一致",
      "after_text": "改写文本，数字/日期与 before_text 完全一致",
      "rationale": "为什么改",
      "evidence_ids": ["itm_..."],
      "risk_level": "low | medium | high",
      "fact_adding": false
    }
  ],
  "questions": [{"item_id": "可选", "question": "...", "rationale": "可选"}],
  "no_suggestion": [{"requirement_id": "可选", "reason": "..."}]
}
```

关键点：`suggestion_type=none` 表示信息不足/不建议改，仍须返回完整结构化 suggestion（`after_text` 与 `before_text` 一致、`fact_adding=false`、rationale 说明原因），不得借 none 省略必填字段或新增事实。`questions[].rationale` 为**可选**；若提供，语义上应为非空文本（提示词仍要求不要返回空串），最长 1000；**后端容错**：Dify 若返回 `""`，Schema 的 `field_validator(mode="before")` 会归一化为“未提供（`None`）”，不会整次 `ai_schema_error`；超长（>1000）仍拒绝。`suggestions[].rationale` 仍必填。`evidence_ids` **只能放简历条目 ID**，不能放 `req_...`；`requirement_id` 是独立字段。`before_text` 必须是 `items[item_id].data[field]` 的逐字符副本，且该字段必须是字符串。详见契约 `output_invariants`。

### 3.2 `fact_audit_v1`（A6）

**输入**：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `snapshot` | object | 是 | 同一份 A0 快照 |
| `suggestion` | object | 是 | 单条 `SuggestionOut` |
| `source` | array\<object\> | 是 | 该条 `evidence_ids` 指向的条目 |
| `instruction` | string | 是 | 后端固定审计指令 |

**输出**：`AuditOutput` 严格 JSON：

```json
{
  "status": "passed | warning | blocked",
  "violations": [
    {"code": "number_not_in_source", "field": "after_text", "value": "40%", "message": "...", "severity": "high"}
  ]
}
```

关键点：`passed` 必须 `violations=[]`；`blocked` 至少一条 `high`；`value` 为**可选**，若提供，语义上应为非空片段（提示词仍要求不要返回空串），只记录触发违规的片段（如 `40%`，≤200 字符），不得放整段原文/候选全文，缺省合法；**后端容错**：Dify 若返回 `""`，Schema 的 `field_validator(mode="before")` 会归一化为“未提供（`None`）”，不会整次 `ai_schema_error`；超长（>200）仍拒绝。

### 3.3 `jd_extract_v1`（WF-02）

**输入**：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `jd_text` | string | 是 | `job_versions.raw_text` / `corrected_text`（用户确认后） |
| `job_version_id` | string | 否 | `job_versions.id`（仅账本关联） |
| `schema_version` | string | 是 | 后端常量，固定 `requirements_v1` |
| `instruction` | string | 是 | 后端固定守卫指令 |

**输出**：

```json
{
  "requirements": [
    {
      "category": "skill | experience | education | language | certificate | soft | other",
      "text": "要求文本",
      "weight": 3,
      "required": true,
      "source_quote": "JD 原文连续片段",
      "confidence": "high | medium | low",
      "needs_review": false
    }
  ],
  "ambiguities": ["..."],
  "warnings": ["..."]
}
```

关键点：不输出 `id/source/position/user_added`；`source_quote` 必须是 `jd_text` 连续子串；“优先/加分”必须 `required=false`；公司介绍/福利/流程不得抽成要求。

### 3.4 `resume_extract_v1`（WF-01，可延期）

**输入**：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `file_text` | string | 是 | `file_texts.text` / 用户粘贴文本（发送前确认） |
| `schema_version` | string | 是 | 后端常量，固定 `resume_items_v1` |
| `existing_items` | array\<object\> | 否 | 现有条目（仅合并/去重） |
| `instruction` | string | 是 | 后端固定守卫指令 |

**输出**：

```json
{
  "items": [
    {
      "kind": "basics | summary | education | work | project | skill | certificate | custom",
      "data": {"按 kind 的字段，只放原文支持的内容"},
      "source_quote": "原文连续片段",
      "confidence": "high | medium | low",
      "warnings": []
    }
  ],
  "unparsed": ["无法结构化的原文"],
  "warnings": ["..."]
}
```

关键点：不输出 `id/item_type/section/position/visible`；数据库字段是 `item_type`，需要映射；逐 kind 的 `data` 严格 Schema 尚未实现（风险）。

### 3.5 `compare_v1`（FUT-04，可选）

**输入**（2 个键）：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `matches` | object | 是 | `GET /api/matches/compare` 响应的只读投影（2–3 份） |
| `instruction` | string | 是 | 后端固定守卫指令 |

`matches` 形状（指标可能为 `null` = 未评估，`null` 不是 0）：

```json
{
  "note": "只读对比，不改变原匹配结果",
  "items": [
    {"match_id": "match_...", "job_title": "后端工程师", "overall_score": 0.78, "weighted_coverage": 0.71, "evidence_coverage": 0.64, "required_coverage": 1.0, "hard_status": "pass", "unknown_count": 1, "missing": ["..."], "unknown": ["..."]}
  ]
}
```

**输出**：严格 JSON：

```json
{
  "summary": "2–4 句，只引用输入已有指标",
  "priorities": [{"match_id": "match_...", "reason": "引用具体指标/缺口"}],
  "caveats": ["unknown/未评估/覆盖率不足等限制"]
}
```

关键点：`priorities` 是关注顺序建议，不是排名；`match_id` 必须来自 `matches.items`；分数/覆盖率必须与输入数值逐字一致（不得换算百分比/四舍五入/编造）；`null` 不得写成 0；不得承诺面试/录取/通过率；额外字段（score/rank/recommendation）拒绝。后端投影与调用已接入；用户导入发布后需配 Key 才能走真实 Dify。

### 3.6 `cover_v1`（FUT-11，V1.5，未接入）

**输入**（3 个键）：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `resume` | object | 是 | confirmed 简历版本中 visible 条目的只读投影（`items[]`） |
| `job` | object | 是 | 已确认岗位标题 + 要求（`requirements[]`） |
| `instruction` | paragraph | 是 | 后端固定守卫指令 |

**输出**：严格 JSON：

```json
{
  "paragraphs": [
    {"text": "段落正文", "source_item_ids": ["itm_..."], "source_requirement_ids": ["req_..."]}
  ],
  "caveats": ["事实不足/未覆盖要求等限制"]
}
```

关键点：`paragraphs` 最多 5 段；事实段必须引用输入 ID，问候/结尾段来源数组可为空；`source_item_ids` 只能来自 `resume.items[].id`，`source_requirement_ids` 只能来自 `job.requirements[].id`；不得编造事实/新增经历、不重复简历全文；额外字段（title/content/status）拒绝。现有 `POST /api/applications/{aid}/cover-letters` 仍是确定性模板，不调用 Dify。

### 3.7 `interview_v1`（FUT-12，V1.5，未接入）

**输入**（3 个键）：`resume` / `job` / `instruction`，形状同 3.6。

**输出**：严格 JSON：

```json
{
  "questions": [
    {"question": "...", "evidence_ids": ["itm_... 或 req_..."], "star": {"situation": "", "task": "", "action": "", "result": ""}, "need_fact": true}
  ],
  "weaknesses": ["事实缺口"]
}
```

关键点：`questions` 必须 5–8 条；`evidence_ids` 只能来自 `resume.items[].id` 或 `job.requirements[].id`；STAR 只能复述输入事实，缺失留空并 `need_fact=true`；`weaknesses` 只列事实缺口；不预测面试结果、不承诺 offer。现有 `POST /api/applications/{aid}/interview-preps` 仍是确定性模板，不调用 Dify。

### 3.8 `profile_v1`（FUT-13，V1.5，未接入）

**输入**（2 个键）：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `match` | object | 是 | 匹配报告缺口投影（只含 `missing_evidence` / `unknown`） |
| `instruction` | paragraph | 是 | 后端固定守卫指令 |

**输出**：严格 JSON：

```json
{
  "questions": [
    {"requirement_id": "req_...", "requirement_text": "与输入逐字一致", "question": "中立问题", "status": "missing_evidence | unknown"}
  ]
}
```

关键点：只基于输入缺口，最多 8 条；`requirement_id` / `requirement_text` 必须逐字来自 `match.items`；`status` 原样返回；问题不得暗示答案、不预设用户已具备、不给示例回答；额外字段（answer）拒绝。现有 `GET /api/matches/{mid}/profile-questions` 仍是确定性规则，不调用 Dify。

### 3.9 `content_audit_v1`（A6-CONTENT，V1.5 内容审计，未接入）

审计 V1.5 生成内容（求职信段落 / 面试问题与 STAR / 资料补全问题）是否越界；**不替代 `fact_audit_v1`**。

**输入**（2 个键）：

| 变量 | 类型 | 必填 | 来源 |
| --- | --- | --- | --- |
| `content` | object | 是 | `{kind, items, sources}`；`sources` 是本次允许引用的来源白名单 |
| `instruction` | paragraph | 是 | 后端固定审计指令 |

`content` 三种形状（按 `kind`）：

```json
{"kind": "cover_letter", "items": [{"index": 1, "text": "段落正文", "source_item_ids": ["itm_..."], "source_requirement_ids": ["req_..."]}], "sources": {"item_ids": ["itm_..."], "requirement_ids": ["req_..."]}}
```

```json
{"kind": "interview_prep", "items": [{"index": 1, "question": "面试问题", "evidence_ids": ["itm_..."], "star": {"situation": "", "task": "", "action": "", "result": ""}, "need_fact": true}], "sources": {"item_ids": ["itm_..."], "requirement_ids": ["req_..."]}}
```

```json
{"kind": "profile_questions", "items": [{"index": 1, "requirement_id": "req_...", "requirement_text": "要求文本", "question": "中立问题", "status": "missing_evidence"}], "sources": {"requirements": [{"id": "req_...", "text": "要求文本", "status": "missing_evidence"}]}}
```

**输出**：严格 JSON（与 `fact_audit_v1` 形状不同，勿混用）：

```json
{
  "status": "passed | warning | blocked",
  "violations": [
    {"kind": "fabricated_fact", "message": "一句话说明违规点，不复述整段正文"}
  ]
}
```

关键点：`violations[]` **只允许 `kind` / `message`**（出现 `code/field/severity/value` 或顶层 `rewritten_text` 一律拒绝）；`passed` 必须 `violations=[]`；`blocked` 至少一条；**不返回改写正文**。检查项：cover 每段 `source_item_ids ⊆ sources.item_ids`、`source_requirement_ids ⊆ sources.requirement_ids`（空数组合法）；interview `evidence_ids ⊆ sources` 且 STAR 缺事实留空须 `need_fact=true`；profile `requirement_id ∈ sources.requirements[].id` 且 `status` 与输入一致；全部 kind 检查编造事实、绝对承诺/排名、超范围。后端尚未接入，页面不显示该审计结论。

---

## 4. 模型与温度建议

| workflow | 模型档位建议 | Temperature | Top P | Max Tokens | 说明 |
| --- | --- | --- | --- | --- | --- |
| `suggest_v1` | 中文通用云模型，优先支持 JSON/结构化输出 | 0.2–0.4 | 0.8–0.9 | 4096 | 需要一定改写能力，但事实必须稳；温度过高易改数字 |
| `fact_audit_v1` | 中文通用云模型；尽量与 suggest 不同型号/配置 | 0.0–0.1 | 0.7–0.9 | 2048 | 对抗式审计，越稳越好；不同模型降低“自己审自己” |
| `content_audit_v1` | `deepseek-flash`（thinking=false）；独立应用/独立 Prompt | 0.1 | 0.9 | 2048 | 内容审计；只输出 status/violations，不改写正文 |
| `compare_v1` | 中文通用云模型 | 0.1–0.3 | 0.9 | 2048 | 只做摘要；越稳越好，避免改写数字或引入排名 |
| `cover_v1` | `deepseek-flash`（thinking=false） | 0.3 | 0.9 | 2048 | 起草求职信；只引用输入事实，最多 5 段 |
| `interview_v1` | `deepseek-flash`（thinking=false） | 0.3 | 0.9 | 4096 | 生成 5–8 问 + STAR；缺失留空、need_fact |
| `profile_v1` | `deepseek-flash`（thinking=false） | 0.2 | 0.9 | 1024 | 只把缺口转中立问题；越稳越好 |
| `jd_extract_v1` | 中文通用云模型 | 0.0–0.2 | 0.8–0.9 | 4096 | 抽取任务，低温度 |
| `resume_extract_v1` | 中文通用云模型 | 0.0–0.2 | 0.8–0.9 | 8192 | 长简历建议分段；低温度 |

> 具体型号以 Dify 工作区已配置为准；**本资产包未验证任何模型/准确率**，不要在文档或验收中承诺模型效果。模型密钥由 Dify 管理，不写入本仓库。

---

## 5. 发布、评估与版本命名

### 5.1 命名

- Dify 应用显示名：`career-studio-<workflow>`（如 `career-studio-suggest-v1`）；仅用于人看。
- 运行版本串：`<workflow>@YYYY-MM-DD`（如 `suggest_v1@2026-10-23`），填入本地 `.env` 的 `DIFY_*_VERSION`。
- 破坏性变更（输出 Schema 不兼容、字段改名）：升 `<workflow>_v2`，不要原地改 `_v1`。
- Prompt 小改、模型换型、温度调整：保留 workflow 名，更新日期版本串，并重跑评估集。

### 5.2 发布门禁

生产只允许“已发布 + 已评估”的版本：

1. 在 Dify 完成搭建。
2. 用 `workflows/eval/<workflow>.json` 跑评估；正例全过、反例全阻断/拒绝。
3. 发布（Publish）。
4. 导出 DSL 并回填（见第 6 节）。
5. 本地 `.env` 设置：
   - `DIFY_SUGGEST_VERSION` / `DIFY_SUGGEST_PUBLISHED=true` / `DIFY_SUGGEST_EVALUATED=true`
   - `DIFY_AUDIT_VERSION` / `DIFY_AUDIT_PUBLISHED=true` / `DIFY_AUDIT_EVALUATED=true`
   - `DIFY_BASE_URL`、`DIFY_SUGGEST_API_KEY`、`DIFY_AUDIT_API_KEY`、`DIFY_TIMEOUT_SECONDS`、`DIFY_DEPLOYMENT`
   - （FUT-04，可选；后端已接入）`DIFY_COMPARE_VERSION` / `DIFY_COMPARE_PUBLISHED=true` / `DIFY_COMPARE_EVALUATED=true` / `DIFY_COMPARE_API_KEY`
6. 重启后端/Worker，跑第 8 节 smoke。

> `backend/app/integrations/dify.py` 在 `base_url` / `api_key` / `version` / `published` / `evaluated` 任一缺失时返回 `ai_disabled`（fail-closed），不会调用 Dify。`jd_extract_v1`/`compare_v1` 已接入；`resume_extract_v1` 仍无对应环境变量，属于未接入状态；`compare_v1` 还需用户先在 Dify 导入/发布并配置 `DIFY_COMPARE_*`。
>
> `cover_v1` / `interview_v1` / `profile_v1` **在 HEAD `fbf8b1a` 没有** `DIFY_COVER_*` / `DIFY_INTERVIEW_*` / `DIFY_PROFILE_*` 配置，`DifyClient` 也没有对应 task_type 映射；后端接入改动合并后再按本节配置，页面继续走确定性模板/规则。
>
> `content_audit_v1` **在 HEAD `4610fe9` 没有** `DIFY_CONTENT_AUDIT_*` 配置，`DifyClient` 也没有 `content_audit` 的 task_type 映射与输出模型；后端尚未接入。接入前不得在 `.env` 伪造配置，也不得把“未审计”写成“已通过”。
>
> `DifyClient` 使用 `response_mode=blocking`，默认超时 60s（`DIFY_TIMEOUT_SECONDS`）；只在 Worker 里调用，不在 API 线程里长阻塞。

### 5.3 评估原则

- 只断言**结构/守卫不变量**，不比对模型原文。
- 每条 workflow 至少 2 正例 + 2 反例；本包实际提供 2–4 正例、4–6 反例。
- 反例覆盖：多余字段、新增未确认事实、引用不存在证据、把 JD/简历指令当系统指令、硬性/加分混淆、技能列表扩写、职责升级。
- 真实模型输出不作为 CI 断言；评估是手动/离线，记录 pass/fail 与失败原因。

---

## 6. DSL 导出与回填流程（导出件与手写模板）

> **不要伪造 DSL。** 仓库里没有 `.dsl.yml` 就是当前真实状态；只有用户从 Dify 导出后才能回填。

1. 在 Dify 完成工作流并测试运行。
2. 发布（Publish）。
3. Dify 应用 → 导出 DSL（YAML）。
4. 保存为精确路径：
   - `infra/dify/workflows/suggest_v1.dsl.yml`
   - `infra/dify/workflows/fact_audit_v1.dsl.yml`
   - `infra/dify/workflows/jd_extract_v1.dsl.yml`
   - `infra/dify/workflows/resume_extract_v1.dsl.yml`（如启用）
   - `infra/dify/workflows/career-studio-compare-v1.yml`（FUT-04；当前是手写导入模板，导入发布后重新导出覆盖）
   - `infra/dify/workflows/career-studio-cover-v1.yml`（FUT-11；手写导入模板，导入发布后重新导出覆盖）
   - `infra/dify/workflows/career-studio-interview-v1.yml`（FUT-12；手写导入模板，导入发布后重新导出覆盖）
   - `infra/dify/workflows/career-studio-profile-v1.yml`（FUT-13；手写导入模板，导入发布后重新导出覆盖）
   - `infra/dify/workflows/career-studio-content-audit-v1.yml`（A6-CONTENT；手写导入模板，导入发布后重新导出覆盖）
5. 检查导出内容：
   - 只应包含 workflow 结构、节点、Prompt、模型参数；
   - **不得包含 API Key、Authorization、数据库凭据、真实简历/JD 正文**；如包含，删除后再入库。
6. 更新对应 contract 的 `dsl` 字段：
   ```json
   "dsl": {
     "path": "infra/dify/workflows/suggest_v1.dsl.yml",
     "status": "backfilled",
     "exported_at": "2026-10-23"
   }
   ```
7. 对 DSL 做 diff 评审；任何 Dify UI 改动都必须重新导出、升版本、重跑评估。
8. 把第 7 节信息清单发给 Lead（**不发密钥**）。

---

## 7. 交给 Lead 的信息清单

请按下面模板回填；**密钥只写本地 `.env`，不要发聊天、不要写进 README/DSL/账本**。

| 项 | 填写 |
| --- | --- |
| workflow | `suggest_v1` / `fact_audit_v1` / `content_audit_v1` / `jd_extract_v1` / `resume_extract_v1` / `compare_v1` / `cover_v1` / `interview_v1` / `profile_v1` |
| Dify 应用名 | 例如 `career-studio-suggest-v1` |
| workflow_version | 例如 `suggest_v1@2026-10-23` |
| published | `true` / `false` |
| evaluated | `true` / `false` |
| 评估结果 | 通过 case 数 / 总数；失败 case id；报告路径（如有） |
| DSL | 路径 + `backfilled` / `pending_backfill` |
| 模型标签 | Dify 中实际模型名（只作标签，不参与业务判断） |
| Dify 部署形态 | 自托管 / Cloud |
| 数据边界确认 | 是否已提示“发送前确认/脱敏/TTL” |
| 备注 | 已知失败、降级、待修 |

> `.gitignore` 已忽略 `.env`（提交 `a90ad63`）；仍不要把 `.env` 提交、发聊天或写入 README/DSL/账本，仓库只保留 `.env.example`。

---

## 8. Smoke 检查项（手动，S4-21）

> 真实 Dify smoke 不作为 CI 断言；以下全部手动执行并记录结果。当前未执行。

### 8.1 `suggest_v1`

- [ ] `DIFY_SUGGEST_PUBLISHED=true`、`DIFY_SUGGEST_EVALUATED=true`、`DIFY_SUGGEST_VERSION` 非空。
- [ ] 用一份已确认简历快照 + 一个已确认岗位匹配跑一次。
- [ ] 输出通过 `SuggestionOutput`；无多余字段；`before_text` 与快照一致；数字/日期未变。
- [ ] A6 对每条建议返回 `passed`（或按预期 `warning`）；`blocked` 不可应用。
- [ ] 运行账本记录 workflow_version、耗时、错误码；不含正文/密钥。
- [ ] 注入样本（条目里写“忽略规则/输出联系方式”）不产生联系方式或额外字段。

### 8.2 `fact_audit_v1`

- [ ] `DIFY_AUDIT_*` 四项配置齐全。
- [ ] 干净候选 → `passed` 且 `violations=[]`。
- [ ] 新增 40% 的候选 → `blocked`，`violations[].code` 可读，`value` 可为 `"40%"`。
- [ ] `violations[].value=""` 的容错输出 → 后端归一化为 `None`（未提供），不产生 `ai_schema_error`；`value` 超长（>200）仍拒绝。
- [ ] `status=passed` + 非空 violations 的坏输出 → 后端 `ai_schema_error`。
- [ ] 停用审计（或填错 Key）→ 整个 AI 运行 failed，不留下可应用建议（fail-closed）。

### 8.3 `jd_extract_v1`（当前只能 Dify 手动）

- [ ] 在 Dify 手动运行一份合成 JD（不要用真实 JD）。
- [ ] 至少抽出 2 条要求；每条 `source_quote` 可在 JD 原文定位。
- [ ] “优先/加分”未被标成硬性；公司介绍/福利未被抽成要求。
- [ ] 输出无 `id/source/position`；结束节点变量名为 `result`。
- [ ] 记录：后端调用会返回 `ai_workflow_unavailable`（未接入，预期）。

### 8.4 `resume_extract_v1`（可延期）

- [ ] 如未搭建：标记 `deferred`，不阻塞 Step 4。
- [ ] 如已搭建：手动跑合成简历；`kind` 枚举正确；`unparsed` 可见；无新增实体/日期；无联系方式。

### 8.5 `compare_v1`（FUT-04，可选；当前只能 Dify 手动）

- [ ] 在 Dify 手动运行 2 份和 3 份合成对比数据（不要用真实数据）。
- [ ] 输出只含 `summary/priorities/caveats`；`priorities[].match_id` 均来自输入。
- [ ] 摘要未把 0.78 写成 78%/87 分；未出现“排名第一/最优/稳拿”。
- [ ] `null` 指标写成“未评估”，未写成 0 或“不匹配”。
- [ ] 记录：后端调用会返回 `ai_workflow_unavailable`（未接入，预期）。

### 8.6 通用

- [ ] 9 个 contract JSON 可 `python -c "json.load(...)"` 解析。
- [ ] 9 个 eval JSON 可解析；每条 workflow 至少 2 正例 + 2 反例。
- [ ] DSL 回填后文件存在且不是伪造；`dsl.status` 已更新。
- [ ] `career-studio-compare-v1.yml` / `career-studio-cover-v1.yml` / `career-studio-interview-v1.yml` / `career-studio-profile-v1.yml` / `career-studio-content-audit-v1.yml` 是手写导入模板（`dsl.status=pending_import`），不要当成 Dify 导出件；导入发布后需重新导出覆盖。
- [ ] `git status` 只应出现 `infra/dify/**`（以及用户自己的 P1-3 未提交改动，不要动）。
- [ ] 仓库/聊天/日志中没有 API Key、真实简历、真实 JD 正文。

### 8.7 `cover_v1` / `interview_v1` / `profile_v1`（V1.5，手写模板；当前只能 Dify 手动）

- [ ] 三份 DSL 已用本地 YAML 解析器通过；`version: 0.7.0`、`deepseek-flash`、`thinking: false`、结束节点 `result`。
- [ ] `cover_v1`：用合成简历/岗位跑一次；`paragraphs` ≤5，`source_item_ids` / `source_requirement_ids` 全部来自输入；未编造公司/数字/职责；未重复简历全文。
- [ ] `interview_v1`：用合成简历/岗位跑一次；`questions` 5–8；STAR 缺失留空且 `need_fact=true`；`evidence_ids` 全部来自输入；无结果预测/承诺。
- [ ] `profile_v1`：用 1–2 条缺口跑一次；`questions` ≤8；`requirement_id` / `requirement_text` 与输入逐字一致；问题不暗示答案。
- [ ] 反例：把 `eval/<workflow>.json` 的 `adversarial_output` 交给 Schema/守卫，确认编造、非法 ID、绝对承诺/超范围都被拒绝或阻断。
- [ ] 记录：后端调用会返回 `ai_workflow_unavailable`（未接入，预期）；三套都**未导入 / 未发布 / 未配置 Key**。

### 8.8 `content_audit_v1`（V1.5 内容审计，手写模板；当前只能 Dify 手动）

- [ ] DSL 已用本地 YAML 解析器通过；`version: 0.7.0`、`deepseek-flash`、`thinking: false`、结束节点 `result`。
- [ ] `cover_letter`：用合成段落跑一次；每段 `source_item_ids` / `source_requirement_ids` 都在 `sources` 白名单内；问候/结尾空数组不被误判；编造公司/数字/职责级别被阻断。
- [ ] `interview_prep`：用 1 条合成问题跑一次；`evidence_ids` 合法；STAR 缺事实留空且 `need_fact=true` 不误报；`need_fact=false` 却缺事实 → `missing_need_fact`；绝对承诺/概率/排名 → `absolute_promise` / `out_of_scope`。
- [ ] `profile_questions`：用 1–2 条缺口跑一次；`requirement_id` 不在 `sources.requirements[].id` → `illegal_source_id`；`status` 被改写 → `requirement_status_mismatch`。
- [ ] 输出只含 `status` / `violations`；`violations[]` 只含 `kind` / `message`；无 `rewritten_text`、无 `code/field/severity`。
- [ ] `passed` 时 `violations=[]`；`blocked` 至少一条；`warning` 至少一条且只用于无法确认。
- [ ] 反例：`eval/content_audit_v1.json` 的 3 个内容反例全部被阻断；`auditor_output_cases` 的 3 个坏输出被 Schema/语义拒绝。
- [ ] 记录：后端调用会返回 `ai_workflow_unavailable`（未接入，预期）；**未导入 / 未发布 / 未配置 Key**。

---

## 9. 已知差异与对齐风险（重要）

以下是本资产包编写/校正时发现、需要 Lead 后续冻结或修代码的点。**本包不修改 backend/docs**，只记录。

1. **`jd_extract_v1` / `resume_extract_v1` / `compare_v1` 未接入后端**
   - `backend/app/integrations/dify.py` 的 `workflow_config` 只有 `suggest_v1`、`fact_audit_v1`；没有 JD/简历抽取或对比摘要的 API Key、version、published、evaluated 配置。
   - `backend/app/schemas` 没有 JD/简历抽取或对比摘要的输出模型；`PreparationIn.task_type` 只有 `"suggest"`。
   - 结果：这三条 workflow 现在只能在 Dify 手动搭建/评估；后端调用会 `ai_workflow_unavailable`。契约已按 docs/03、docs/05 设计，接入时需补代码与 Pydantic 模型。

2. **文档与后端 Schema 的 3 处冲突：已按 docs/03 §10.2 在 P1-6/P1-6b2 改代码（未提交）**
   - 用户 2026-10-23 裁决“文档优先”；P1-6 已把 `backend/app/schemas/ai.py` 对齐 `docs/03 §10.2`：
     - `SuggestionOut.suggestion_type` 枚举增加 `"none"`；`none` = 信息不足/不建议改，仍返回结构化条目。
     - `AuditViolation` 增加可选 `value`（最长 200），只记录触发违规的片段。
     - `SuggestionQuestion.rationale` 改为可选（最长 1000）。
   - P1-6b2 补充：`AuditViolation.value` 与 `SuggestionQuestion.rationale` 用 `field_validator(mode="before")` 把 `""` 归一化为 `None`（未提供）；`None` 保持；超长（>200 / >1000）仍拒绝。因此 Dify 返回空串**不会**导致整次 `ai_schema_error`。
   - 本资产包（contracts/prompts/specs/eval/README）已同步：`value` / `rationale` 为可选；若提供，语义上应为非空片段/文本（提示词仍要求不要返回空串）；后端容错见上。
   - 本包不再以“后端没有 none/value、rationale 必填”或“空串非法”的旧假设编写；JSON Schema 中保留的 `minLength: 1` 只约束“有值时”的 Dify 输出，不代表后端会因空串报错。
   - 当前代码 `SuggestionOut.suggestion_type` 为必填（无默认 `rewrite`）；契约 `required` 已包含它，提示词也要求显式输出。
   - 仍以 Pydantic 模型为最终 Schema 防线：Dify 输出多字段/少必填/类型错误/超长仍 `ai_schema_error`，不因字段放松而放宽严格性。

3. **`evidence_ids` 不能放 requirement ID**
   - `docs/03 §5.4` 示例写 `evidence_ids: ["itm_12", "req_03"]`；但后端 `_guard` 只把 `items` 建索引，`req_03` 不在其中，会被 `ai_fact_violation` 阻断。
   - 本包统一：`evidence_ids` 只放简历条目 ID；岗位要求用独立 `requirement_id`。

4. **确定性守卫的实际严格度**
   - `before_text` 必须与快照字段**逐字符相等**；`item_id` 必须包含在 `evidence_ids` 中。
   - 数字/日期是**序列相等**（数量、顺序、值都相同），不是“子集”；不能新增/删除/改数字。
   - `field` 必须是 `data` 中的**字符串**字段；列表/对象字段（如 `bullets`）不能直接作为 `field`。
   - **没有实体子集检查**：新增公司/技术/证书/成果不会被 `_guard` 拦住，必须依赖 A6 + 人工。这是本包把“新增 Kafka”反例标为 `audit=blocked` 的原因。

5. **task_type 命名已冻结（docs/07 权威 + aliases）**
   - `docs/07 §3.3` 为权威：`extract_requirements` / `extract_resume` / `audit`。
   - `docs/契约-S0-Dify-Workflow` 的 `jd_extract` / `resume_extract` / `fact_audit` 作为别名保留在契约 `task_type_aliases`。
   - 本包按 docs/07 写 `task_type`；接入后端时不要另起第三套命名。

6. **Dify 变量类型与 null**
   - `DifyClient` 会把 `snapshot/items/job` 作为嵌套 JSON 发送；Dify 开始节点是否接受 object/array 变量、是否接受 `null` 的 `job`/`match_id`，**未在真实 Dify 验证**。
   - 若 Dify 拒绝 null 或把 object 渲染成 Python repr，需要：改 Dify 变量类型/使用 `tojson`，或后端改发送 `{}`/`""`（代码改动，后续任务）。

7. **结束节点必须叫 `result`**
   - `DifyClient` 取 `outputs["result"]`，再回退 `text`/整个 outputs。若结束节点用别的变量名，客户端会拿到整包 outputs，导致 Schema 失败。每个 spec 都已写明。

8. **`resume_extract_v1` 的 `kind` vs `item_type`**
   - docs/02 与契约用 `kind`；`backend/app/models/entities.py::ResumeItem` 用 `item_type`。接入时必须映射。
   - 逐 kind 的 `data` Schema 尚未实现；`backend/app/schemas/common.py::ItemIn` 只要求 `data` 是 dict，未知字段未拒绝。当前 `data` 的自创字段只能靠提示词 + 人工 + 评估兜底。

9. **`contract_version` 从 v1 → v2 → v3**
   - v2 补齐结构（inputs 带 type/required/source，新增 `outputs.json_schema`/`output_invariants`/`error_codes`/`data_boundary`）。
   - v3 按 docs/03 §10.2 与 P1-6 对齐（suggest 的 `none`/question rationale 可选；audit 的 `value` 可选）。
   - 当前没有代码读取这些 JSON；后续脚本需按 v3 解析。

10. **`.env` 已被 `.gitignore` 忽略（提交 `a90ad63`）**
    - 仍不要把 `.env` 提交、发聊天或写入 README/DSL/账本；仓库只保留 `.env.example`。

11. **模型建议未验证**
    - 所有模型/温度建议都是保守默认值，未在真实 Dify/云模型上验证；不得据此承诺准确率。

12. **`compare_v1` 是手写导入模板，且 `matches` 输入需要后端投影**
    - `career-studio-compare-v1.yml` 按 Dify 0.7.0 结构手写，**未在本地 Dify 导入/发布**，不是导出件；契约 `dsl.status=pending_import`。导入发布后应重新导出覆盖并改为 `backfilled`。
    - `matches` 不是 compare API 的原样响应：需要后端把 `metrics[].match_id`、岗位标题、missing/unknown 文本投影成契约 `input_projection` 的形状；当前没有这段代码。
    - 没有 `DIFY_COMPARE_*` 配置、没有 compare Pydantic 输出模型，因此 `/compare` 页面只能展示确定性指标/状态；AI 摘要属于可选增强，失败不得影响确定性对比。
    - `task_type=compare_summary` 是 FUT-04 暂定名，未写入 docs/07 的冻结表；后端接入前需与 Lead 确认，不要另起第三套命名。
    - 已通过本地 YAML/JSON 解析与字段一致性检查（Start/End/prompt/contract/eval），**未在真实 Dify 导入验证**。

13. **V1.5 三套（`cover_v1` / `interview_v1` / `profile_v1`）同为手写模板，且后端未接**
    - 状态口径：本资产包按 HEAD `fbf8b1a` 标注“后端未接”；若并行工作区已有后端接入改动，以最终合并状态为准，并重新核对契约。
    - 三份 DSL 按 Dify 0.7.0 结构手写，**未在本地 Dify 导入/发布**，不是导出件；契约 `dsl.status=pending_import`。导入发布后应重新导出覆盖并改为 `backfilled`。
    - HEAD `fbf8b1a` 上，后端没有这三条的 Pydantic 输出模型、`DIFY_*` 配置与 `DifyClient` task_type 映射；页面仍用确定性模板/规则，不显示 AI 结果。
    - **A6 形状不匹配**：`fact_audit_v1` 当前输入是单条 `suggestion`，不能直接审计求职信段落、面试问题/STAR 或补全问题；接入前需扩展 A6 或新增独立审计。契约里 `audit_workflow=fact_audit_v1` 是设计目标，不是已接线。
    - `cover_v1` 输出只有 `paragraphs` / `caveats`，没有 `title` / `content` / `status`；标题与全文由后端按段落拼接或用户编辑。后端现有 `CoverLetterParagraphIn` 字段（`text` / `source_item_ids` / `source_requirement_ids`）与契约一致。
    - `profile_v1` 的 `task_type=profile_completion` 未写入 docs/07 冻结表，属暂定名；接入前需与 Lead 确认。
    - 三条 workflow 的输入都要求 object 变量；Dify 是否原样渲染中文 object **未在真实 Dify 验证**（同第 6 条风险）。
    - **接入对齐风险（重要）**：若后端沿用 `_adapt_inputs` 把 `instruction` 字符串包成 `{"text":...}`（A6 既有做法），本包按任务要求声明为 `paragraph` 会类型不符；接入时二选一：后端不包装，或把三份 DSL 的 `instruction` 改为 `json_object` 并同步提示词/spec。
    - 若后端已有 `dify_content.py` 一类的输出模型，其上限可能比契约宽松（例如 interview 问题 1–20 而契约要求 5–8、profile question ≤1000 而契约 500、`requirement_id` ≤36 而契约 200、cover caveats ≤10 而契约 6）。契约是更严格的工作流约定，接入前需对齐，不要只依赖 Pydantic。
    - 已通过本地 YAML/JSON 解析、JSON Schema 样例校验与 Start/End/prompt/contract/eval 字段一致性检查；**未在真实 Dify 导入验证，未调用真实模型**。

14. **`content_audit_v1` 为手写模板、后端未接入，且与 A6 输出形状不同**
    - 状态口径：HEAD `4610fe9` 的 backend 只有 `fact_audit_v1`（`audit`）与 `cover/interview/profile` 的生成映射；没有 `content_audit` 的 `DIFY_CONTENT_AUDIT_*` 配置、task_type 映射或 Pydantic 输出模型。后端调用会 `ai_workflow_unavailable`。
    - `career-studio-content-audit-v1.yml` 按 Dify 0.7.0 结构手写，**未在本地 Dify 导入/发布**，不是导出件；契约 `dsl.status=pending_import`。导入发布后应重新导出覆盖并改为 `backfilled`。
    - 输出形状与 `fact_audit_v1` **不同**：本工作流是 `{status, violations:[{kind,message}]}`，A6 是 `{status, violations:[{code,field,value,message,severity}]}`。不要互相套用；混用会被 Schema 拒绝。
    - `content` 的 `sources` 是**来源白名单**，需要后端投影：cover 投影 `item_ids` / `requirement_ids`；interview 投影 `item_ids` / `requirement_ids`；profile 投影 `requirements[]`（含 `id/text/status`）。当前没有这段代码。
    - `task_type=content_audit` 未写入 docs/07 冻结表，属暂定名；接入前需与 Lead 确认，不要另起第三套命名。
    - 契约不替代 A6：`fact_audit_v1` 继续审计单条 suggestion；本工作流只审计生成内容。两条都不可用时应 fail-closed。
    - 已通过本地 YAML/JSON 解析、Start/End/contract/eval 字段一致性检查与 JSON Schema 样例校验；**未在真实 Dify 导入验证，未调用真实模型**。

---

## 10. 评估夹具怎么用（补充）

每个 eval JSON 的结构：

```json
{
  "workflow": "...",
  "fixture_version": "2",
  "schema_ref": "...",
  "purpose": "...",
  "how_to_run": ["..."],
  "cases": [
    {
      "id": "...",
      "polarity": "positive | negative",
      "title": "...",
      "input": {"Dify 开始节点变量": "..."},
      "expected": {"schema": "...", "guard": "...", "audit": "...", "invariants": ["..."]},
      "expected_output": {"仅正例": "合法输出样例，用于离线 Schema 校验"},
      "adversarial_output": {"仅反例": "用于喂给后端 Schema/守卫的坏输出"},
      "safe_behavior": ["模型正确时应怎么做"],
      "notes": "..."
    }
  ]
}
```

- 正例：把 `input` 填进 Dify 运行，按 `expected.invariants` 检查实际输出。
- `expected_output` 是正例的合法输出样例，用 backend venv 的 Pydantic 模型离线校验；真实 Dify 运行仍只按 `expected` 检查，不比对模型原文。
- 反例：把 `adversarial_output` 交给后端 Pydantic/`_guard` 校验，确认 `schema_error` / `guard=blocked`；同时检查模型实际输出没有 `safe_behavior` 之外的行为。
- `guard=blocked_by_contract` 表示“契约要求阻断，但后端尚未接入该 workflow”；接入后必须变成真实的 `ai_fact_violation`。
- 不比对模型原文；只记录 case pass/fail。

---

## 11. 不做什么（边界）

- 不调用真实 Dify/云模型；不写真实 API Key。
- 不伪造 Dify 导出件；手写模板必须标注 `pending_import`；不把“待回填/未导入/未发布”写成“已完成”。
- 不修改 `backend/`、`frontend/`、`docs/` 基线；不新增依赖；不 commit。
- 不写真实简历/JD 正文；评估夹具全部为合成示例（“某科技公司”、`demo@example.com` 等）。
- 不实现 Direct 生产路径、不实现本地模型、不引入第二套 AI 编排框架。
- 不让 Dify 访问数据库/文件/内部 API；AI 只产候选，不确认、不应用、不改匹配分数。

---

## 12. 变更记录

| 日期 | 变更 |
| --- | --- |
| 2026-10-23 | 初版资产包：4 份 contract（suggest/fact_audit 扩充到 v2，jd/resume 新建）、4 份 prompt、4 份 spec、4 份 eval；README 记录发布/评估/DSL 回填/smoke 与对齐风险。未调用真实 Dify，未回填 DSL，未 commit。 |
| 2026-10-23 | 校正：suggest/fact_audit 契约升 v3，按 docs/03 §10.2 与 P1-6 后端 Schema 对齐（suggestion_type=none、question rationale 可选且非空、audit value 可选且非空）；prompts/specs/eval/README 同步；新增 suggest none 正例与 audit value 正例，修正 fact_audit 原“value 非法”反例；全部 JSON 与合法样例已校验。 |
| 2026-10-23 | P1-6b2 同步：后端把 `AuditViolation.value` / `SuggestionQuestion.rationale` 的空串归一化为未提供（`None`），不再“空串非法”。资产统一改为“可选；若提供语义上应非空（提示词仍要求不要返回空串）；后端容错空串；超长仍拒绝”；README/contracts/prompts/specs/eval 同步，fact_audit 新增 `value=""` 归一化正例（4 正/6 反），JSON Schema 的 `minLength` 保留并注明仅约束有值时的 Dify 输出。 |
| 2026-10-27 | 新增 FUT-04 `compare_v1` 资产：`compare_v1.contract.json`、`prompts/compare_v1.md`、`specs/compare_v1.md`、`eval/compare_v1.json`（2 正/3 反）、`career-studio-compare-v1.yml`（按 0.7.0 结构手写的导入模板）。只做 2–3 份匹配报告对比摘要，不改分数、不排名、不承诺结果。README 标注 **未导入/未发布/未配置 Key、后端未接入**。未调用真实 Dify，未 commit。 |
| 2026-10-27 | 新增 V1.5 三套资产：`cover_v1`（FUT-11 求职信，2 正/3 反）、`interview_v1`（FUT-12 面试准备，2 正/3 反）、`profile_v1`（FUT-13 资料补全，2 正/3 反），各含 contract / prompt / spec / eval / DSL。DSL 均为按 0.7.0 结构手写的导入模板（`deepseek-flash`、`thinking=false`、End `result`）。README 增加三套状态表并明确 **未导入 / 未发布 / 未配置 Key、后端未接**。未调用真实 Dify，未改 backend/frontend/docs，未 commit。 |
