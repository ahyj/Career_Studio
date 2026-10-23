# Career Studio

## 本地开发

后端：`cd backend; uv run uvicorn app.main:app --reload`

迁移：`cd backend; uv run alembic upgrade head`

> 先迁移，再启动：后端启动时不再自动建表，Alembic 是唯一建表路径。
> 首次运行或拉取新代码后，先执行 `uv run alembic upgrade head`，再启动 uvicorn；
> 否则接口会因缺表而失败。

前端：`cd frontend; pnpm install; pnpm dev`
