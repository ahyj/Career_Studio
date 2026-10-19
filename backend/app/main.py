from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.api.routes import router
from app.db.session import Base, engine
from app.models import *
app=FastAPI(title="Career Studio API", version="0.1.0")
Base.metadata.create_all(engine)
app.include_router(router, prefix="/api")
@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
@app.exception_handler(Exception)
def errors(_, exc): return JSONResponse(status_code=500,content={"code":"internal_error","message":"internal error"})
