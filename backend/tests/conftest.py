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
# 测试沿用 local-owner 测试数据；认证自身由 test_auth.py 直接覆盖，不让 150 个旧用例全部改登录。
os.environ["AUTH_DISABLED"] = "true"
os.environ["AI_PROVIDER"] = "dify"
for _name in ("DIFY_BASE_URL", "DIFY_SUGGEST_API_KEY", "DIFY_SUGGEST_VERSION", "DIFY_AUDIT_API_KEY", "DIFY_AUDIT_VERSION"):
    os.environ[_name] = ""
for _name in ("DIFY_SUGGEST_PUBLISHED", "DIFY_SUGGEST_EVALUATED", "DIFY_AUDIT_PUBLISHED", "DIFY_AUDIT_EVALUATED"):
    os.environ[_name] = "false"
# V1.5 内容工作流默认未配置：测试必须显式 monkeypatch，避免 shell/.env 里的真实
# Key 让用例意外走 Dify 或发起网络请求。
for _name in ("DIFY_COVER_API_KEY", "DIFY_COVER_VERSION", "DIFY_INTERVIEW_API_KEY", "DIFY_INTERVIEW_VERSION", "DIFY_PROFILE_API_KEY", "DIFY_PROFILE_VERSION", "DIFY_CONTENT_AUDIT_API_KEY", "DIFY_CONTENT_AUDIT_VERSION"):
    os.environ[_name] = ""
for _name in ("DIFY_COVER_PUBLISHED", "DIFY_COVER_EVALUATED", "DIFY_INTERVIEW_PUBLISHED", "DIFY_INTERVIEW_EVALUATED", "DIFY_PROFILE_PUBLISHED", "DIFY_PROFILE_EVALUATED", "DIFY_CONTENT_AUDIT_PUBLISHED", "DIFY_CONTENT_AUDIT_EVALUATED"):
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


@pytest.fixture(autouse=True)
def _cancel_residual_ai_runs():
    """用例结束后取消残留的 queued AI 运行/任务，避免共享临时库跨用例污染。

    背景：所有用例共用一个临时 SQLite 库（见文件头）。上一用例留下的 queued AIRun
    会被下一用例的 run_once() 优先领取，断言就会落到错误运行上。
    这里只清理 queued 状态，不碰 running/succeeded/failed 账本，也不影响用例内部断言。
    移除条件：测试改为每个用例独立数据库/事务，或 run_once 支持按 run_id 限定。
    """
    yield
    from app.db.session import SessionLocal
    from app.models import AIRun, Task
    from app.services.ai import cancel_run

    with SessionLocal() as session:
        queued_runs = [(run.owner_id, run.id) for run in session.query(AIRun).filter_by(status="queued").all()]
        for owner, run_id in queued_runs:
            try:
                cancel_run(session, owner, run_id)
            except (ValueError, AttributeError):
                # 运行在读取后已被其他路径处理、或任务行缺失时忽略；清理不能反过来弄挂用例。
                session.rollback()
        # 兜底：没有对应 AIRun 的 queued ai_run 任务同样不能留给下一个用例。
        session.query(Task).filter_by(status="queued", kind="ai_run").update(
            {"status": "cancelled", "error_code": "ai_cancelled"}, synchronize_session=False
        )
        session.commit()
