"""账号、密码哈希与可撤销会话（FUT-02）。

密码用 Argon2（pwdlib）；会话 token 由 secrets 生成，Cookie 只放原始 token，
数据库只存 SHA-256。所有登录失败按 username+client 做简单窗口限流。
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from pwdlib import PasswordHash
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import User, UserSession

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
PASSWORD_HASH = PasswordHash.recommended()
_LOGIN_WINDOW_SECONDS = 60
_LOGIN_MAX_FAILURES = 5
_LOGIN_FAILURES: dict[str, deque[float]] = defaultdict(deque)


class AuthError(ValueError):
    """带固定错误码的认证失败，路由层直接转 400/401。"""


def _utc(value: datetime) -> datetime:
    """SQLite 读出 naive datetime；项目时间全部按 UTC 生成。"""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def normalize_username(username: str) -> str:
    return username.strip().lower()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _check_rate_limit(key: str) -> None:
    """同一 username+client 一分钟最多 5 次失败；成功登录会清空窗口。"""
    now = time.monotonic()
    bucket = _LOGIN_FAILURES[key]
    while bucket and now - bucket[0] > _LOGIN_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= _LOGIN_MAX_FAILURES:
        raise AuthError("auth_rate_limited")


def _record_failure(key: str) -> None:
    _LOGIN_FAILURES[key].append(time.monotonic())


def register(db: Session, username: str, password: str) -> User:
    """公开注册；首个账号提升 admin，后续账号统一 user。"""
    name = normalize_username(username)
    if not USERNAME_RE.fullmatch(name):
        raise AuthError("invalid_username")
    if db.query(User).filter(func.lower(User.username) == name).first():
        raise AuthError("username_taken")
    is_first = db.query(func.count(User.id)).scalar() == 0
    user = User(
        id="local-owner" if is_first else None,
        username=name,
        password_hash=PASSWORD_HASH.hash(password),
        role="admin" if is_first else "user",
        must_change_password=False,
    )
    if user.id is None:
        # 交给模型默认 uuid4；显式赋 None 会让 SQLAlchemy 生成默认值。
        user.id = __import__("uuid").uuid4().hex
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_session(db: Session, user: User) -> str:
    """创建服务端会话并返回原始 token；过期时间默认 7 天。"""
    raw = secrets.token_urlsafe(48)
    db.add(UserSession(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.auth_session_days),
    ))
    db.commit()
    return raw


def login(db: Session, username: str, password: str, client_key: str = "") -> tuple[User, str]:
    name = normalize_username(username)
    key = f"{name}:{client_key}"
    _check_rate_limit(key)
    user = db.query(User).filter(func.lower(User.username) == name).first()
    ok = bool(user and not user.disabled and PASSWORD_HASH.verify(password, user.password_hash))
    if not ok:
        _record_failure(key)
        raise AuthError("auth_invalid_credentials")
    _LOGIN_FAILURES.pop(key, None)
    return user, create_session(db, user)


def authenticate(db: Session, raw_token: str | None) -> User | None:
    """校验 Cookie token：未撤销、未过期、账号未禁用。"""
    if not raw_token:
        return None
    row = db.query(UserSession).filter_by(token_hash=_hash_token(raw_token), revoked_at=None).first()
    if not row or _utc(row.expires_at) <= datetime.now(timezone.utc):
        return None
    user = db.query(User).filter_by(id=row.user_id, disabled=False).first()
    return user


def logout(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    row = db.query(UserSession).filter_by(token_hash=_hash_token(raw_token)).first()
    if row and row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()


def change_password(db: Session, user: User, old_password: str, new_password: str) -> None:
    if not PASSWORD_HASH.verify(old_password, user.password_hash):
        raise AuthError("auth_invalid_credentials")
    user.password_hash = PASSWORD_HASH.hash(new_password)
    user.must_change_password = False
    # 改密后撤销其他设备会话，只保留当前请求的会话（由路由层决定保留的 token）。
    db.query(UserSession).filter_by(user_id=user.id, revoked_at=None).update(
        {"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False
    )
    db.commit()


def create_initial_admin(db: Session) -> User | None:
    """从 INITIAL_ADMIN_PASSWORD 初始化 admin；已存在则幂等返回。"""
    existing = db.query(User).filter(func.lower(User.username) == "admin").first()
    if existing:
        return existing
    password = settings.initial_admin_password
    if not password:
        raise AuthError("initial_admin_password_missing")
    user = User(id="local-owner", username="admin", password_hash=PASSWORD_HASH.hash(password), role="admin", must_change_password=False)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
