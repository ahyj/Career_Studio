"""Alembic 环境入口：建表只走迁移脚本，不参与应用启动。

为什么 ini 必须保持 ASCII：
- Alembic 用系统 locale 读取 alembic.ini（中文 Windows 是 cp936），
  非 ASCII 注释会抛 UnicodeDecodeError，连 `alembic current` 都会失败；
  因此中文说明统一放在本文件与 README，ini 只保留 ASCII 配置。
- script_location/prepend_sys_path 使用 %(here)s，避免依赖执行目录。
"""
from logging.config import fileConfig
import os
from alembic import context
from app.db.session import Base
from app.models import *
config=context.config
if config.config_file_name and config.get_section("loggers"): fileConfig(config.config_file_name)
# 迁移目标以环境变量 DATABASE_URL 为准（.env 已由 config 加载），
# alembic.ini 里的 SQLite URL 只作为无环境变量时的本地兜底。
if os.getenv("DATABASE_URL"):
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
target_metadata=Base.metadata
def run_migrations_offline():
    context.configure(url=config.get_main_option("sqlalchemy.url"),target_metadata=target_metadata,literal_binds=True,compare_type=True)
    with context.begin_transaction(): context.run_migrations()
def run_migrations_online():
    from sqlalchemy import engine_from_config, pool
    connectable=engine_from_config(config.get_section(config.config_ini_section,{}),prefix="sqlalchemy.",poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection,target_metadata=target_metadata,compare_type=True)
        with context.begin_transaction(): context.run_migrations()
if context.is_offline_mode(): run_migrations_offline()
else: run_migrations_online()
