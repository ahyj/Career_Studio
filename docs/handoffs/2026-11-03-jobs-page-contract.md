# 2026-11-03 岗位页改造契约（公司名 / JD 图片 / 新建弹窗 / 分页）

> 授权：用户 2026-11-03 同意「最小后端改动」：`jobs.company` + `job_versions.jd_image` 两列落库；其余按前端页面改。
> 上轮约束「只改前端页面」在本轮按用户选择扩展为：**只加这两列与对应 API 字段**，不改匹配算法、状态机、Dify、其他表结构。

---

## 1. 后端契约

### 1.1 迁移 `0019_job_company_jd_image`

- `jobs` 新增 `company VARCHAR(200) NULL`（默认空；旧数据为 NULL，展示为空）。
- `job_versions` 新增 `jd_image TEXT NULL`（JD 截图 data URL；默认 NULL）。
- 必须 `upgrade` / `downgrade` 往返；SQLite 用 `batch_alter_table` 保证兼容；不得改 0018 及更早迁移。
- `docs/02` §4.5/§4.6 一带需同步字段说明（Lead 负责文档）。

### 1.2 模型

- `Job.company: str | None`
- `JobVersion.jd_image: str | None`

### 1.3 Schema（`backend/app/schemas/matching.py`）

- `JobCreate`：`title: str`、`jd_text: str = ""`、`company: str = ""`（≤200）、`jd_image: str = ""`（≤1_200_000 字符）。
- `JobVersionUpdate`：`title`、`jd_text` 保持必填；新增 `company: str | None = None`、`jd_image: str | None = None`。
  - `None` 表示“本次不修改该字段”（兼容旧调用方，避免把已有公司名/JD 图片清空）。
  - 传空串表示显式清空。
- `JobOut`/`JobVersionOut`（或对应序列化 dict）新增 `company`（Job 级）、`jd_image`（Version 级）。
- 校验：`jd_image` 只接受空串或 `data:image/(jpeg|png|webp);base64,` 前缀；前缀非法 → 服务端丢弃（存 NULL），不 500；长度超限 → 422。

### 1.4 序列化/服务（`backend/app/services/matching.py`）

- `list_jobs` / `get_job` / `create_job` / `update_job_version` 透传 `company` 与 `jd_image`。
- `create_job`：同时创建 version 时写入 jd_text/jd_image。
- `update_job_version`：仅当 `company is not None` 时更新 `job.company`；仅当 `jd_image is not None` 时更新 `version.jd_image`；草稿不可改的既有校验不变。
- 不改匹配、覆盖率、证据逻辑。

---

## 2. 前端契约（`frontend/src/pages/Jobs.vue`）

### 2.1 新建岗位改弹窗

- 顶部「新建岗位」/空态「创建第一条岗位」→ 打开 `el-dialog`（标题「新建岗位」）：
  - 岗位名称（必填，≤200）；
  - 公司名称（选填，≤200）；
  - JD 原文（选填 textarea，可直接粘贴文字；图片可在创建后于编辑区补充）。
  - 底部「取消 / 创建岗位」；创建成功关闭弹窗、刷新列表、选中新岗位第一版；失败就地显示错误，不关闭。
- 调用 `POST /api/jobs`，body 带 `{title, company, jd_text}`；不再用写死的「新岗位」。

### 2.2 岗位内容与版本

- 新增「公司名称」输入（编辑区顶部，草稿可改；已确认只读，展示文本）。
- JD 原文增加「文字 / 图片」两种模式：
  - 文字：现有 textarea。
  - 图片：上传 JPG/PNG/WebP → canvas 压缩（最长边 ≤1600、JPEG 0.85，data URL ≤800k）→ 预览 + 「更换图片 / 移除图片」；保存进 `jd_image`。
  - 模式切换不销毁另一份内容；保存时同时提交 `jd_text` 与 `jd_image`。
  - 图片模式：「AI 提取要求」禁用，并说明「图片 JD 暂不支持自动提取要求，请切到文字模式或手工添加要求」。
- 左边岗位列表项显示：岗位名称 + 公司（有则显示，无则不显示）+ 版本/要求数；报告头部显示「公司 · 岗位名」。

### 2.3 结构化要求引导

- 要求区顶部加说明卡（静态文案，不自动造数据）：
  - 写什么：一行一条、可核对的要求（技能 / 经验 / 学历 / 证书 / 其他），例如「技能 · Python」「经验 · 5 年以上后端经验」「学历 · 本科及以上」。
  - 权重 1–3 与「必选」的含义；至少 1 条才能确认岗位；匹配报告按这些条目逐条给证据。
  - 空态时显示「还没有要求，点『添加要求』按上面的例子逐条写」。
- 要求行编辑：分类下拉（技能/经验/学历/证书/其他）、要求描述（带示例 placeholder）、权重、必选、删除；按钮「添加要求」保留。
- 保留「AI 提取要求」按钮与既有逻辑。

### 2.4 左侧岗位列表分页

- 客户端分页：每页 8 条；列表下方分页条（上一页 / 第 x/y 页 / 共 n 个岗位 / 下一页）。
- 搜索命中后回到第 1 页；新建岗位后回到第 1 页并选中；外部选中不在当前页时自动跳到对应页。
- 不新增后端分页接口；列表容器不出现长列滚动（页面级不横向溢出）。

### 2.5 其他

- 只改 `frontend/src/pages/Jobs.vue` 与新增 `frontend/src/pages/jobsPage.ts` + `jobsPage.spec.ts`（分页/JD 图片校验等纯函数单测）。
- 不改其它页面、App.vue、styles/、后端其它逻辑、路由。
- 保留现有全部功能（搜索、版本历史、diff、生成匹配、导出、删除岗位、只读/草稿态）。
- 注释中文写意图；每页一个 h1；1440/1024/768/390 无页面横向溢出。

---

## 3. 文件所有权

| 施工方 | 文件 |
| --- | --- |
| backend-jobs | `backend/app/models/entities.py`、`backend/app/schemas/matching.py`、`backend/app/services/matching.py`、`backend/alembic/versions/0019_job_company_jd_image.py`、`backend/tests/`（新增/必要更新） |
| frontend-jobs | `frontend/src/pages/Jobs.vue`、`frontend/src/pages/jobsPage.ts`、`frontend/src/pages/jobsPage.spec.ts` |
| Lead | 契约、E2E、QA 截图、集成修复、docs 02/08/dev-log |

## 4. 验收

```bash
cd backend && .venv/Scripts/python.exe -m pytest -q   # 基线 305 passed，不得新增失败
cd frontend && npx vitest run && npx vite build       # 基线 121 tests
backend/.venv/Scripts/python.exe e2e/run_e2e.py       # 5/5（Lead）
```

## 5. 禁止

- 不改匹配算法/状态机/Dify/其它表；不新增依赖；不写真实 JD/简历/联系方式。
- 不改 `AGENTS.md`、`Vibe/`、`.env`、CI；不 commit。
