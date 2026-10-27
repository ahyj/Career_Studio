"""FastAPI 认证依赖：owner 永远来自当前会话，禁止客户端指定。"""
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import db
from app.core.config import settings
from app.models import User
from app.services.auth import authenticate


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail={"code": "auth_required", "message": "auth_required"})


def current_user(request: Request, session: Session = Depends(db)) -> User:
    """读取 HttpOnly Cookie 会话；测试环境显式 AUTH_DISABLED=true 时使用本地 owner。"""
    if settings.auth_disabled:
        return User(id=settings.owner_id, username="admin", role="admin", password_hash="", must_change_password=False)
    user = authenticate(session, request.cookies.get(settings.auth_cookie_name))
    if user is None:
        raise _unauthorized()
    return user


def current_owner(user: User = Depends(current_user)) -> str:
    """所有业务查询的唯一 owner 来源；admin 也不能跨 owner 读取。"""
    return user.id
