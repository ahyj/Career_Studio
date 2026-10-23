# API 契约（Step 0）

所有业务请求使用固定本地 `owner_id`，错误格式为 `{code,message,details?}`。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/health`, `/ready` | 服务状态 |
| POST | `/api/files` | 上传 PDF/DOCX/MD |
| GET | `/api/files/{id}/text` | 查看提取文本 |
| POST | `/api/resumes` | 创建简历和初始 draft |
| GET | `/api/resumes/{id}` | 读取简历及版本 |
| PUT | `/api/resume-versions/{id}/items` | 保存 draft 条目 |
| POST | `/api/resume-versions/{id}/confirm` | 确认版本 |
| POST | `/api/resume-versions/{id}/restore` | 从历史创建新 draft |

确认版本不可修改；恢复永远创建新版本。

`PUT /api/resume-versions/{vid}/items` 保存 draft 条目：请求体 `{revision, items}`（`revision` 为 int 且 >=1；严格 Schema，多余字段 422 `validation_error`）；成功整体替换条目并 `revision+1`，响应含 `revision`；`revision` 不匹配返回 409 `revision_conflict`；`confirmed` 版本返回 400 `confirmed_version_immutable`（优先于 revision 校验）。
