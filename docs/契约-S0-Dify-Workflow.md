# Dify Workflow 契约（Step 0）

生产路径固定为 Dify + 云模型。Step 0 只冻结接口，不接真实 Dify。

| task_type | workflow_version | 输入 | 输出 | 失败码 |
|---|---|---|---|---|
| resume_extract | resume_extract_v1 | A0 简历文本快照 | `items[]` 候选条目 | `SCHEMA_INVALID`, `PROVIDER_ERROR` |
| jd_extract | jd_extract_v1 | A0 JD 文本快照 | `requirements[]` | `SCHEMA_INVALID`, `PROVIDER_ERROR` |
| suggest | suggest_v1 | A0 匹配证据快照 | `suggestions[]` | `SCHEMA_INVALID`, `FACT_GUARD_BLOCKED` |
| fact_audit | fact_audit_v1 | 建议及证据 | `audit_status`, `violations[]` | `AUDIT_FAILED` |

所有输出先过 Pydantic Schema、事实守卫和独立 A6 审计。AI 不写 confirmed 版本。
