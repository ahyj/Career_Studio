"""后端测试夹具：每个 pytest 会话使用独立临时 SQLite 库，不碰开发库。

为什么环境变量必须在导入 app 之前设置：
- app.core.config.Settings 在 import 时读取 DATABASE_URL/STORAGE_DIR，app.db.session
  紧接着用该 URL 创建 Engine；
- tests/test_api.py 在模块顶层 import app.main，而 pytest 会先导入 conftest、再收集测试模块，
  因此只能在 conftest 模块顶层设置环境变量。若放进 fixture，app 已绑定开发库，
  测试会写入 backend/career_studio.db。
- 这里没有用 tmp_path_factory：它要等到 fixture 阶段才可用，晚于测试模块导入。
  所以用 tempfile.mkdtemp 在模块级建临时目录，由会话级 fixture 负责升级与收尾清理。

临时库生命周期：
- 会话开始：对临时空库执行 `alembic upgrade head`（Alembic 是唯一建表路径）；
- 会话结束：关闭连接并删除临时目录（含 SQLite 文件与上传文件）；
- 升级失败或 pytest 异常退出时，由 atexit 兜底清理。

为什么显式固定 OWNER_ID/DIFY_*：
- 这些值来自外部 shell，若被污染，测试会偏离“本地 owner + Mock/fail-closed”的预期分支。
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# 必须在任何 app 模块导入之前执行：Settings 在 import 时就把这些值固化下来。
_TEST_ROOT = Path(tempfile.mkdtemp(prefix="career-studio-pytest-"))
_TEST_DB = _TEST_ROOT / "test.db"
_TEST_STORAGE = _TEST_ROOT / "storage"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["STORAGE_DIR"] = str(_TEST_STORAGE)
os.environ["OWNER_ID"] = "local-owner"
os.environ["AI_PROVIDER"] = "dify"
for _name in ("DIFY_BASE_URL", "DIFY_SUGGEST_API_KEY", "DIFY_SUGGEST_VERSION", "DIFY_AUDIT_API_KEY", "DIFY_AUDIT_VERSION"):
    os.environ[_name] = ""
for _name in ("DIFY_SUGGEST_PUBLISHED", "DIFY_SUGGEST_EVALUATED", "DIFY_AUDIT_PUBLISHED", "DIFY_AUDIT_EVALUATED"):
    os.environ[_name] = "false"

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _cleanup() -> None:
    """释放 Engine 并删除临时目录；atexit 与 fixture 都会调用，重复执行安全。"""
    try:
        from app.db.session import engine

        engine.dispose()
    except Exception:
        # app 尚未导入或导入失败时，只做目录清理。
        pass
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)


atexit.register(_cleanup)


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """会话级建库：用临时空库跑 alembic upgrade head，结束后清理临时目录。"""
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    # ini 已用 %(here)s；这里再显式覆盖，避免 pytest cwd 不在 backend 时解析失败。
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    # 显式覆盖 URL：即使 alembic.ini 的 sqlalchemy.url 指向开发库，也不会写开发库。
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    try:
        # 升级失败也要走 finally 清理：否则会话 setup 抛错会遗留临时目录。
        command.upgrade(config, "head")
        yield
    finally:
        _cleanup()
