# 真实 Dify smoke 记录（本地 Dify）

> 日期：2026-10-23
> 代码：`develop` @ `75b6f8a`
> 范围：WF-04 suggest_v1 + A6 fact_audit_v1 的真实 HTTP 调用；WF-02 尚未接后端。
> 安全：API Key 只在本地 `.env`，本文件与日志不含任何 Key；测试使用临时 SQLite/临时存储并自动清理。

## 1. 环境

| 项 | 值 |
| --- | --- |
| Base URL | `http://localhost/v1`（本地 Dify） |
| Suggest 应用 | `career-studio-suggest-v1`，版本串 `suggest_v1@2026-10-23` |
| Audit 应用 | `career-studio-fact-audit-v1`，版本串 `audit_v1@2026-10-23` |
| 标志 | suggest/audit 均 `PUBLISHED=true`、`EVALUATED=true`（本地自声明） |
| 代码路径 | `DifyClient` + `_adapt_inputs`；smoke：`backend/scripts/dify_smoke.py` |

## 2. 关键适配

Dify 0.7 的 Start 变量没有数组类型，`items`/`source` 只能声明为 `json_object`。后端内部仍使用数组（与契约、Mock、评测一致），在 HTTP 边界由`DifyClient._adapt_inputs` 转换：

- `suggest_v1.items`: `[...]` → `{"items": [...]}`；
- `fact_audit_v1.source`: `[...]` → `{"items": [...]}`；
- `fact_audit_v1.instruction`: 字符串 → `{"text": "..."}`；
- 值为 `None` 的可选字段直接省略（Dify 对 json_object 的 null 会报参数错误）。

Mock 客户端不经过该转换，现有测试/契约不受影响；新增 `backend/tests/test_dify_transport.py` 锁定。

## 3. 真实运行结果

命令：

```powershell
cd backend
uv run python scripts/dify_smoke.py
```

### 运行 1（全 none）

```json
{
  "run_id": "3ed40f12-c8fc-421f-8e4e-f7ac9343ffe8",
  "status": "succeeded",
  "provider": "dify",
  "workflow_version": "suggest_v1@2026-10-23",
  "duration_ms": 4272,
  "suggestions": 1,
  "audit_statuses": {"passed": 1},
  "types": {"none": 1},
  "questions": 2,
  "no_suggestion": 1,
  "steps": [
    {"step": "suggest_v1", "status": "succeeded", "duration_ms": 4267},
    {"step": "fact_audit_v1", "status": "succeeded", "duration_ms": 1189}
  ],
  "decided": {"suggestion_id": "012f5ae4-...", "decision": "rejected"},
  "note": "本次只有 none 建议，已按规则拒绝，不生成 draft"
}
```

### 运行 2（none + rewrite，成功 apply）

```json
{
  "run_id": "93a40c48-13bf-4316-8656-6ea2ac8ed172",
  "status": "succeeded",
  "provider": "dify",
  "workflow_version": "suggest_v1@2026-10-23",
  "duration_ms": 5723,
  "suggestions": 2,
  "audit_statuses": {"blocked": 1, "passed": 1},
  "types": {"none": 1, "rewrite": 1},
  "questions": 2,
  "no_suggestion": 2,
  "steps": [
    {"step": "suggest_v1", "status": "succeeded", "duration_ms": 5716},
    {"step": "fact_audit_v1", "status": "succeeded", "duration_ms": 1697}
  ],
  "decided": {"suggestion_id": "dda11fee-...", "decision": "accepted"},
  "applied_draft_version_id": "7f5cd425-1987-4f66-98df-007a682d1b0f"
}
```

## 4. 结论与剩余风险

- 真实 suggestion → 独立 A6 → 人工决定 → apply 新 draft 的闭环已跑通；两次运行均 `succeeded`，第二次产生新 draft。
- `blocked` 建议被审计阻断，未被接受/应用；`none` 只能拒绝，符合后端守卫。
- 真实模型可能全部返回 `none`（运行 1），这属于建议质量，不是链路失败；smoke 已覆盖两种结果。
- 未验证：云端 Dify、长输入/超时、并发、真实 JD 提取（WF-02 未接后端）、账本字段（AI03）。
- `items` 的 Dify Start `max_length=5` 仍需注意：当前 smoke 只选 4 条；超过 5 条可能被 Dify 输入校验拒绝。
