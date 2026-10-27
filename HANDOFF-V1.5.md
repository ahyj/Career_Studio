# Career Studio V1.5 交接文档

> 日期：2026-10-27
> 分支：`develop`
> 代码 HEAD：本轮提交见 `git log -1`
> 结论：**V1.5 六项功能首版已可正常使用；Dify 内容工作流已接代码，真实四套 workflow 尚未全部发布/配置。**

---

## 1. 本轮完成了什么

### FUT-12 面试准备标注
- 每个问题新增 `practice_status`：`todo / cannot / need_fact / ready`（待标注/不会/需补事实/已准备）。
- 这是**用户标注**，不是 AI 判断；生成时 `need_fact=true` 自动标 `need_fact`，其余 `todo`。
- PATCH 可修改并持久化；前端面试准备抽屉每个问题有 4 段式 Element Plus 单选。
- 非 draft 只读；移动端自动换行。

### FUT-14 批量匹配排序/成本
- `/batch` 批量匹配结果支持“输入顺序 / 按岗位标题”排序，仅影响展示。
- 明示成本：“确定性规则，不调用 Dify，预计 0 次 AI 请求”；没有伪造金额。
- 失败项仍单独列出，不混入成功排序。

### 真实 Dify smoke
- 对本地 Dify 执行了三套内容 workflow（匿名样例，不读业务库）：
  - `cover_v1`：OK，返回 `paragraphs + caveats`，来源 ID 为输入真实 ID。
  - `interview_v1`：OK，返回 `questions + weaknesses`，缺失 STAR 留空并 `need_fact=true`。
  - `profile_v1`：OK，返回缺口问题，`requirement_id/status` 与输入一致。
- 脚本：`backend/smoke_dify_v15.py`（手动执行，不进 CI）。
- **A6-CONTENT 未配置**（`DIFY_CONTENT_AUDIT_*` 全空），因此真实审计不可用；`blocked` 回退用单元测试覆盖。

### 浏览器 E2E / CI lint
- E2E 投递流程新增：打开求职信 → 空态生成 → 断言正文；打开面试准备 → 生成/加载 → 点击“不会” → 保存 → 验证“已保存”。
- `E2E_REAL_DIFY=1` 时从根 `.env` 读取 `DIFY_*`，跑真实 Dify 浏览器冒烟；本轮 **真实 Dify E2E 5/5 通过**，默认（AI 关闭）E2E 也 5/5 通过。
- CI 后端增加 `python -m compileall -q backend/app backend/tests` 轻量 lint；不引入新依赖。
- 当前：后端 **274 passed**、前端 **49 passed**、E2E **5/5**（真实/fallback 各跑一次）。

### 文档
- `docs/08`、`docs/09` 更新 FUT-12/14、Dify/A6、测试计数。
- `docs/05` 更新 FUT-12/14 实现状态。
- `docs/handoffs/2026-10-27-dify-v15.md` 记录真实 smoke 与 A6 缺口。
- 本文件为根目录交接文档。

---

## 2. 当前可正常使用的功能

| 功能 | 状态 |
| --- | --- |
| FUT-10 投递分析 | 统计/漏斗/渠道/耗时/版本分组/CSV/XLSX |
| FUT-11 求职信 | 生成/编辑/来源 ID/Markdown 导出；Dify `cover_v1` 已接 |
| FUT-12 面试准备 | 问题/STAR/需补事实/用户标注/编辑；Dify `interview_v1` 已接 |
| FUT-13 资料补全 | 缺口问题/回答生成 draft；Dify `profile_v1` 已接 |
| FUT-14 批量匹配 | 批量导入 JD/批量匹配/逐条失败/排序/成本提示 |
| FUT-15 管理员 | 用户元数据/停用/重置密码/审计/备份状态 |
| A6-CONTENT | 资产 + 后端可选审计已接；未配置时只做 Schema/来源校验 |
| 登录/回收站/通知/PDF/OCR | V1.1 既有能力保持 |

---

## 3. 尚未完成 / 未验证

### P0 外部配置
1. **四套 Dify DSL 未全部导入/发布**
   - `cover_v1` / `interview_v1` / `profile_v1` 代码已接，真实 smoke 已通过，但需要确认 Dify 中已发布版本与本地代码一致。
   - `content_audit_v1` 只有资产，**未导入/未发布/未配置**；因此 A6 真实审计尚未生效。
2. **A6 未真正闭环**
   - `DIFY_CONTENT_AUDIT_*` 为空时，内容照常生成但不审计。
   - `blocked` 回退分支仅用 Mock/单元测试验证；真实 A6 尚未跑。
3. **手写 DSL 未在 Dify 重新导出覆盖**
   - `career-studio-cover-v1.yml`、`interview-v1.yml`、`profile-v1.yml`、`content-audit-v1.yml` 是手写模板；导入发布后应重新导出覆盖，避免结构漂移。

### P1 功能缺口
4. FUT-11：PDF/DOCX 导出、历史版本切换、逐句确认。
5. FUT-12：练习记录/结果保存、导出；标注目前只存 questions JSON，无独立历史。
6. FUT-13：回答分类（现在只进 summary）、历史/审计。
7. FUT-14：未任务化/取消/重试/分页；未接批量 JD 解析（WF-02）；成本只是提示，不是真实账单。
8. FUT-15：备份只显示状态，不能执行/恢复；无账号创建/删除；审计无筛选/导出。
9. A8 投递策略摘要未做。
10. 内容生成仍是同步请求，Dify 慢时占用 API 线程。

### P2 质量/发布
11. 真实 A6 浏览器流程未跑（A6 未配置）；真实 Dify 浏览器 E2E 仅覆盖求职信/面试准备，资料补全浏览器流程未加。
12. 首次 push 后 CI 未实跑；CI lint 只是 `compileall`，未引入 ruff/ESLint。
13. `profile_completion`、`content_audit` 的 task_type 尚未写入 docs/07 冻结表。

---

## 4. 下一步建议（按顺序）

1. **Dify 收口**
   - 导入并发布四套 workflow，跑 eval（2 正/3 反），重新导出 DSL。
   - 配置 `.env` 的 `DIFY_CONTENT_AUDIT_*`，重启后端/Worker。
2. **真实 A6 smoke**
   - 用一条匿名样例验证 `passed/warning/blocked`；blocked 时确认回退确定性模板。
3. **FUT-14 生产化**
   - 任务化/取消/重试/分页；如需要再接 WF-02 批量解析。
4. **导出补强**
   - FUT-11 PDF/DOCX；FUT-12 练习记录导出。
5. **发布**
   - push 后跑 CI（迁移/PG/E2E）；补浏览器 AI smoke；更新 docs/07 task_type。

---

## 5. 需要用户完成

1. 在本地 Dify 确认/导入并发布：
   - `infra/dify/workflows/career-studio-cover-v1.yml`
   - `career-studio-interview-v1.yml`
   - `career-studio-profile-v1.yml`
   - `career-studio-content-audit-v1.yml`
2. 用 `infra/dify/workflows/eval/*.json` 跑评估；发布后重新导出覆盖手写 DSL。
3. 在 `.env` 配置（不要提交）：
   ```text
   DIFY_COVER_API_KEY/VERSION/PUBLISHED/EVALUATED
   DIFY_INTERVIEW_API_KEY/VERSION/PUBLISHED/EVALUATED
   DIFY_PROFILE_API_KEY/VERSION/PUBLISHED/EVALUATED
   DIFY_CONTENT_AUDIT_API_KEY/VERSION/PUBLISHED/EVALUATED
   ```
4. 重启后端/Worker；设置页确认 7 套 workflow 状态与连接测试。
5. 首次 push 并确认 CI。
6. 验收 `/applications` 面试准备标注、`/batch` 排序/成本提示、Dify 生成结果。
7. 决定是否继续做 FUT-14 任务化、PDF/DOCX 导出、A8 等 P1 项。

---

## 6. 验证命令

```powershell
cd backend
uv run pytest -q

cd ..\frontend
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run
node node_modules/vite/bin/vite.js build

cd ..\backend
uv run python smoke_dify_v15.py
uv run python ../e2e/run_e2e.py
```

> 注意：`smoke_dify_v15.py` 会调用真实本地 Dify；CI 不执行。E2E 固定使用临时 SQLite，不碰开发库。

---

## 7. 风险

- A6 未配置时，AI 内容没有独立审计；生产前必须配置并验证。
- 手写 DSL 与已发布版本可能漂移，需重新导出。
- 批量匹配仍是同步逐条，数据量大时请求时间会上升。
- `practice_status` 只存在 questions JSON，无独立历史；后续若要统计需新增字段/查询。
- 本轮未提交任何密钥；`.env` 仅由用户本地维护。
