# Career Studio

> 本地优先、证据驱动的个人求职工作台。

Career Studio 把简历和岗位 JD 都变成**可核对的结构化事实**：先用确定性规则给出可解释的
匹配报告（每个分数都能展开到「要求 → 状态 → 证据 → 原因」），再让 AI 在事实边界内逐条
给出建议，由你确认后生成定制简历版本与 PDF，并跟踪每次投递。

**核心立场：AI 只产候选，不写正式版本。** AI 输出必须经过 Schema 校验、事实守卫、独立
审计（A6）和人工逐条确认，且只能生成新的 `draft`，永远不能改写 `confirmed` 版本、
匹配分数或覆盖率。

## 核心功能

- **简历管理**：结构化条目编辑、9 套模板、实时预览、自动保存；`draft/confirmed`
  版本状态机，confirmed 不可变，修改生成新 draft；支持 DOCX 导出。
- **岗位与匹配**：JD 结构化要求；确定性规则引擎打分（同一输入同一结果），
  matched/partial/missing/unknown 四态、证据可定位、unknown 不当 0 分；岗位对比、批量匹配。
- **AI 建议（Dify）**：发送前确认 A0 快照（只发勾选条目、脱敏、TTL）；候选逐条
  接受/修改/拒绝；新增事实单独确认；应用后只生成新 draft。
- **文档导出**：预览与 PDF 走同一条渲染管线（Jinja2 + Playwright Chromium），中文 1–2 页；
  PDF/DOCX 只接受 confirmed。
- **投递跟踪**：独立记录来源/公司名/JD（文字或图片）/简历 PDF 附件/打招呼语/自我介绍/
  投递情况；状态历史追加式，可回看「当时投的是哪版简历、哪份 PDF」。
- **资料库与任务**：文件上传（扩展名 + MIME + 魔数 + 结构校验）、PDF/DOCX/MD 原生提取
  （MVP 无 OCR）；统一任务表 + 独立 Worker（租约/取消/重试）。
- **账号与数据隔离**：本地登录（初始 admin + 可注册普通用户），业务查询强制 `owner_id`。

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3 + TypeScript + Vite + Element Plus + Pinia + TanStack Query |
| 后端 | Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2（同步）+ Alembic |
| 数据库 | PostgreSQL 18（pytest 用临时 SQLite） |
| AI | Dify Workflow + 云模型（唯一生产路径；CI 用 MockDifyClient） |
| 文档渲染 | Jinja2 模板 + Playwright（Chromium 内核） |
| 任务 | DB 任务表 + 独立 Worker 进程（无 Redis/Celery） |
| 运行环境 | Windows 本机（`启动.cmd` / `停止.cmd`） |

## 系统架构

```text
[浏览器：Vue 3 SPA]
      │ /api
      ▼
[FastAPI API] ───► [PostgreSQL]（SQLAlchemy + Alembic 迁移）
   │        └────► [本地文件存储]
   ▼
[tasks 任务表] ───► [Worker 独立进程]
                     ├──► 文件原生提取（PDF/DOCX/MD）
                     ├──► PDF 渲染（Jinja2 + Playwright Chromium）
                     └──► Dify（suggest / fact_audit / jd_extract）
                              │
                              ▼
                  Schema 校验 → 事实守卫 → A6 审计 → 人工逐条确认 → 新 draft

[Matching 匹配引擎]：纯规则（match_v2），不依赖、不调用 AI
```

分层：`api → services → repositories/integrations`；路由薄、业务在 service、
查询与归属校验在 repository。硬规则：匹配不依赖 AI；AI Gateway 不写版本表；
Documents 只读 confirmed；投递只引用不可变版本/PDF；Repository 统一注入 `owner_id`。

## 核心技术实现

### AI 可信管线（AI 只产候选，不落正式库）

```text
用户勾选条目/要求
  → A0 准备快照（脱敏、TTL、不带原文件/联系方式） → 发送前确认
  → Dify Workflow（suggest）
  → Schema 校验（未知字段拒绝）
  → 事实守卫（引用/数字/日期/实体白名单/新增条目检查）
  → A6 独立审计 workflow（失败即阻断，fail-closed）
  → 用户逐条接受/修改/拒绝（新增事实单独确认）
  → 应用：只创建新 draft，原版本不变
```

运行账本记录 model / prompt 版本 / input_hash / tokens / engine_run_id / decided_at，
不存简历与 JD 正文。

### 确定性匹配引擎（match_v2）

规则归一化 JD 要求 + 别名表 → 简历证据索引 → 逐条给出
`matched / partial / missing / unknown` 与证据引用。同一输入同一结果；
`unknown`（简历未提及）不计 0 分、不当「不匹配」；报告可展开到
「要求 → 状态 → 证据 → 原因」。已知限制见 `docs/08` §3.1。

### 预览 = PDF 同一渲染管线

模板 + Jinja2 → 服务端 HTML（前端 shadow DOM 内联实时预览、120ms 防抖）→
同一模板经 Playwright Chromium 打印 PDF。预览与导出零漂移；
PDF/DOCX 只接受 confirmed 版本，历史不可变。

## 快速启动

前置：Windows、Python 3.12 + [uv](https://docs.astral.sh/uv/)、Node.js 22 + pnpm、PostgreSQL 18。

```powershell
# 0) 复制 .env.example 为 .env，填写：
#    DATABASE_URL（postgresql+psycopg://...）、INITIAL_ADMIN_PASSWORD、DIFY_*（可选）

# 1) 后端依赖 + 迁移（Alembic 是唯一建表路径）
cd backend
uv sync --extra test
uv run alembic upgrade head

# 2) 可选：生成演示数据
uv run python scripts/seed_demo.py

# 3) 启动 API（8000）
uv run uvicorn app.main:app --reload

# 4) 初始化 admin（只跑一次，密码读自 .env）
uv run python scripts/init_admin.py

# 5) 另开终端：启动 Worker（异步 AI/PDF 任务）
uv run python -m app.tasks.worker

# 6) 前端（5173，代理 /api → 8000）
cd frontend
pnpm install
pnpm dev
```

打开 `http://127.0.0.1:5173`，初始账号 `admin`，密码取自 `.env` 的
`INITIAL_ADMIN_PASSWORD`；登录后可在「设置 → 修改密码」更换。

**免编辑器启动**：完成上述依赖与初始化后，双击根目录 `启动.cmd`（后台拉起 API/Worker/
前端并自动打开浏览器），停止用 `停止.cmd`；日志在 `.local-run/`。

**Dify（AI 功能的外部依赖）**：需在 Dify 侧建应用、跑评估集并发布，回填
`infra/dify/workflows/` 与 `.env` 的 `DIFY_*`，详见 `infra/dify/README.md`。
Dify 未配置时 AI 功能降级不可用，规则匹配、PDF、手动编辑不受影响。

## 项目说明

**测试情况**（2026-12-09）：后端全量 pytest **313 passed**；E2E Chrome 冒烟 **5/5**；
前端 vitest（12 files / 133 tests）与 `vite build` 于 2026-11-03 轮次通过，之后未复跑。
CI 全部走 Mock，不调用真实 Dify/云模型。

```powershell
cd backend && uv run pytest -q                                   # 后端
cd frontend && pnpm exec tsc --noEmit && pnpm test && pnpm build # 前端
cd backend && uv run python ../e2e/run_e2e.py                    # 期望 ALL PASS: 5/5
```

**当前完成度**：MVP 主链路（简历 → 匹配 → AI 建议 → PDF → 投递）前后端均已落地；
已知断点：编辑页暂无「确认版本」入口，新简历暂不能进入匹配/PDF/投递主链路。

**已知限制**：云端 Dify 需单独配置与复验；匹配对否定句/修饰语为字符级近似；
API 暂无分页、错误体格式待统一。逐项差异见
[`docs/08-实现状态与差异清单.md`](docs/08-实现状态与差异清单.md)。

**文档**：设计基线 `docs/00–07`，实现现状 `docs/08`，验收 `docs/09`，
接手指引 `docs/HANDOFF-V1.5.md`。
