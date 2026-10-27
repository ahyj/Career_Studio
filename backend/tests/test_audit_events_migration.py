"""审计事件迁移 0015：可升级/可回滚，且只在临时库上执行。"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _config(url: str) -> Config:
    """复用项目 alembic 配置，但把 URL 固定到临时库，绝不碰开发库。"""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("prepend_sys_path", str(BACKEND_ROOT))
    config.set_main_option("sqlalchemy.url", url)
    return config


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_audit_events_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    """场景：空库升到 0015 再回滚到 0014；预期表随迁移出现/消失。"""
    url = f"sqlite:///{(tmp_path / 'audit-migration.db').as_posix()}"
    # alembic/env.py 以 DATABASE_URL 为准，必须在执行迁移前覆盖。
    monkeypatch.setenv("DATABASE_URL", url)
    config = _config(url)

    command.upgrade(config, "0015")
    assert "audit_events" in _tables(url)

    command.downgrade(config, "0014")
    assert "audit_events" not in _tables(url)

    command.upgrade(config, "head")
    assert "audit_events" in _tables(url)
