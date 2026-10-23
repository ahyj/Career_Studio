from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.api.routes import router
# 建表只走 Alembic：启动前先执行 `uv run alembic upgrade head`（见 README）。
# 这里不再 create_all，避免 import 阶段隐式建库、绕过迁移链。
app=FastAPI(title="Career Studio API", version="0.1.0")
app.include_router(router, prefix="/api")
@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
@app.exception_handler(Exception)
def errors(_, exc): return JSONResponse(status_code=500,content={"code":"internal_error","message":"internal error"})
