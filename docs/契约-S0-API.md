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
