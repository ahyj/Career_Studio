"""一次性初始化 admin 账号（V1.1）。

读取根 .env 的 INITIAL_ADMIN_PASSWORD，创建 id=local-owner 的 admin；
幂等：admin 已存在直接返回。密码只用于本地登录，不打印、不写代码/文档。
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.db.session import SessionLocal  # noqa: E402
from app.services.auth import AuthError, create_initial_admin  # noqa: E402


def main() -> int:
    with SessionLocal() as session:
        try:
            user = create_initial_admin(session)
        except AuthError as exc:
            print(f"初始化失败: {exc}")
            return 1
    print(f"admin 已就绪: username={user.username} role={user.role} id={user.id}")
    print("初始密码在根目录 .env 的 INITIAL_ADMIN_PASSWORD；登录后请修改密码。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
