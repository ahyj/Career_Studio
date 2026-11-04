# Career Studio

Career Studio 是一个本地单用户的求职工作台：把简历、岗位 JD、确定性匹配、AI 建议审核、PDF 文档与投递记录串成一条可回看的流程。

AI 生产路径固定为 **Dify + 云模型**；AI 只产出候选，必须经过 Schema/事实守卫/A6 审计和人工确认，且只能生成新的 `draft`，不能写 `confirmed` 版本。

## 当前状态

- Step 0：主门禁达成（骨架/契约/CI）；页面/Dify 契约为简版。
- Step 1–3：主门禁达成（上传/提取/查看、简历确认/恢复/预览页数、确定性匹配），剩余质量项已列在 `docs/08`。
- Step 4：代码/Mock + **本地 Dify real smoke 通过**（WF-04 suggest→A6→决定→apply draft；WF-02 JD 提取候选）；AI03 账本字段已补；云端 Dify 仍需单独配置/复验。
- Step 5：PDF 主链路达成（两套模板、预览=PDF、历史不可变、字号 options、>2 页提示）。
- Step 6：投递记录/状态机/事件历史达成，E2E 覆盖。
- Step 7：工作台、设置、资料库/任务抽屉、编辑器自动保存+核对勾选、E2E 5/5、CI、seed、发布清单（`docs/09`）完成。
- 仍待后续：云端 Dify 复验、WF-02 接入后端、账本字段、剩余质量项（以 [`docs/08-实现状态与差异清单.md`](docs/08-实现状态与差异清单.md) 为准）。

## 技术栈

Vue 3 + TypeScript + Vite + Element Plus + Pinia/TanStack Query · FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic · PostgreSQL 18（V1.1 起；pytest 仍用临时 SQLite）· Jinja2 + Playwright（Chromium 内核）· Dify。

## 快速开始（Windows 本机）

前置：Python 3.12 + [uv](https://docs.astral.sh/uv/)、Node.js 22 + pnpm。

```powershell
# 0) 配置根目录 .env（DATABASE_URL 指向本机 PostgreSQL；测试仍用临时 SQLite）
# DATABASE_URL=postgresql+psycopg://postgres:***@127.0.0.1:5432/career_studio

# 1) 后端依赖 + 迁移（Alembic 是唯一建表路径）
cd backend
uv sync --extra test
uv run alembic upgrade head

# 2) 可选：生成演示数据（简历/岗位/匹配）
uv run python scripts/seed_demo.py

# 3) 启动 API（8000）
uv run uvicorn app.main:app --reload

# 4) 首次初始化 admin（读取根 .env 的 INITIAL_ADMIN_PASSWORD；只跑一次）
uv run python scripts/init_admin.py

# 5) 另开终端：启动 Worker（异步 AI/PDF 任务）
cd backend
uv run python -m app.tasks.worker
```

```powershell
# 5) 前端（5173，代理 /api → 8000）
cd frontend
pnpm install
pnpm dev
```

打开 `http://127.0.0.1:5173`，会先进入登录页。初始账号为 `admin`，密码在根目录 `.env` 的 `INITIAL_ADMIN_PASSWORD`；登录后到“设置 → 修改密码”更换，并可删除该环境变量。注册页允许创建普通用户；除 admin 外均只能看到自己的数据。

## 不打开编辑器运行（Windows）

完成上面的依赖安装、数据库迁移和账号初始化后，在项目根目录双击 `启动.cmd`。
脚本在后台启动 API、Worker 和前端，检查本机服务可访问后自动打开
`http://127.0.0.1:5173`。可关闭编辑器和启动窗口；关闭浏览器不会停止服务。
重复启动会复用已记录且正常运行的服务，不会重复启动 Worker。

- 停止：双击 `停止.cmd`，只停止本脚本记录且创建时间匹配的进程树。
  请等待正在进行的 AI/PDF 等任务结束后再停止；脚本不负责等待业务任务完成。
- 日志：根目录 `.local-run/` 下的 `api`、`worker`、`web` 各自有 `.out.log`/`.err.log`；
  每次重新启动会覆盖对应日志。进程记录也在该目录，运行期间不要删除它。
- 前置条件：`backend/.venv`、`frontend/node_modules` 已安装，Node 在 PATH 中；
  PostgreSQL 等已配置的数据库须提前运行。Dify 仍由现有外部服务提供。
- 启动脚本不安装依赖、不迁移数据库、不创建账号、不修改 `.env`，也不配置开机自启。
  端口 8000/5173 被其他服务占用时直接报错，不会结束其他服务。
- 本机访问：仅绑定 `127.0.0.1`，前端沿用 Vite 开发服务器，不作为公网部署方案。
  电脑关机或重启后需再次双击启动；进程意外退出不会自动重启，先停止再重新启动。

不自动打开浏览器：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-run.ps1 -Action start -NoBrowser
```

脚本回归检查：`backend/.venv/Scripts/python.exe scripts/test_local_run.py`。
测试在临时目录启动模拟服务，占用 8000/5173，不访问真实数据库或 Dify；运行前先停止本机服务。

## 配置

复制 `.env.example` 为 `.env`（已被 `.gitignore` 忽略），按需填写：

- `DATABASE_URL`（V1.1 起为 `postgresql+psycopg://...`）、`STORAGE_DIR`、`OWNER_ID`
- 认证：`INITIAL_ADMIN_PASSWORD`、`AUTH_COOKIE_NAME`、`AUTH_SESSION_DAYS=7`、`AUTH_COOKIE_SECURE=false`
- Dify：`DIFY_BASE_URL`、`DIFY_SUGGEST_API_KEY`、`DIFY_SUGGEST_VERSION`、`DIFY_SUGGEST_PUBLISHED`、`DIFY_SUGGEST_EVALUATED`；审计同理 `DIFY_AUDIT_*`

已有 SQLite 数据迁移到 PostgreSQL：

```powershell
cd backend
uv run python scripts/migrate_sqlite_to_postgres.py --target "$env:DATABASE_URL" --yes
```

密钥只放后端环境变量，不进代码/文档/前端；设置页只显示“是否已配置/发布/评估”，不下发密钥。

### Dify（外部阻塞项）

`infra/dify/` 提供 suggest/audit/jd_extract/resume_extract 的 contract、prompt、spec、eval 与接入说明。真实 smoke 需要你：

1. 在 Dify 建应用、按 prompts 配置、跑评估集并发布；
2. 导出 DSL 回填 `infra/dify/workflows/<name>.dsl.yml`；
3. 在 `.env` 配置应用密钥与版本；
4. 回传应用名/版本/发布/评估状态（不要发密钥）。

真实 smoke（需已填 `.env` 且 Dify 应用已发布/评估）：`cd backend; uv run python scripts/dify_smoke.py`。脚本使用临时库，不会碰开发数据；完成前 Step 4 不能宣称关闭。

## 测试

```powershell
# 后端（CI 全部走 Mock，不访问真实 Dify；PDF 用例需本机 Edge/Chrome，Linux CI 会 skip）
cd backend
uv run pytest -q

# 前端
cd frontend
pnpm exec tsc --noEmit
pnpm test
pnpm build
```

CI：`.github/workflows/ci.yml` 跑后端 pytest、前端 tsc/test/build，以及 E2E（Linux 用 Playwright Chromium）；真实 Dify 不在 CI。

5 条端到端冒烟（需系统 Chrome/Edge，自动起停服务与临时库，不碰开发数据）：

```powershell
cd backend
uv run python ../e2e/run_e2e.py
```

期望输出 `ALL PASS: 5/5`。

## 目录

```text
backend/   FastAPI 应用、Alembic 迁移、测试、演示脚本
frontend/  Vue 3 页面（工作台/简历/岗位/建议/文档/投递/设置）
docs/      设计基线 00–07、实现状态 08、dev-log、handoffs
infra/     Dify 资产（contracts/prompts/specs/eval）
```

## 已知缺口（MVP 收尾前）

- 真实 Dify smoke 与已发布 workflow 评估（外部依赖）。
- 5 条 Step 7 e2e、上传/资料库 UI、任务抽屉、编辑器自动保存/“已核对事实”勾选。
- 匹配剩余边界、PDF options/页数提示/字体逐字回归、投递看板与备注编辑。
- CI 未包含 e2e/迁移往返；`ruff`/`pyright`/ESLint 尚未接入。
