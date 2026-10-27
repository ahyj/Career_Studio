#!/usr/bin/env python
"""SQLite -> PostgreSQL 一次性数据迁移脚本（可审计、默认 dry-run）。

职责边界：
- 只负责把现有 SQLite 业务数据复制到已经由 Alembic 建好 schema 的目标库；
- 不修改源库，不执行 DROP/TRUNCATE，不删除源库；
- 不做业务清洗（枚举、JSON 结构校验仍由应用/后续验收负责）。

典型用法（在 backend 目录执行）：
    # 1. 默认 dry-run：只读源库并打印每张表行数、目标库状态，不写目标库
    python scripts/migrate_sqlite_to_postgres.py \
        --target postgresql+psycopg://career:******@localhost:5432/career_studio

    # 2. 确认后真实执行：自动备份源库 -> Alembic 升级目标到 head -> 复制 -> 校验
    python scripts/migrate_sqlite_to_postgres.py \
        --target postgresql+psycopg://career:******@localhost:5432/career_studio --yes

    # 3. 目标库已有业务数据时，必须显式 --replace（会清空目标业务表，危险）
    python scripts/migrate_sqlite_to_postgres.py \
        --target postgresql+psycopg://career:******@localhost:5432/career_studio \
        --yes --replace

为什么按外键（FK）顺序复制：
- PostgreSQL 的外键是即时约束（非 DEFERRABLE），子表行插入时父表行必须已经存在；
- Base.metadata.sorted_tables 会按 FK 依赖给出拓扑顺序，父表先于子表；
- 自引用表（tasks.retry_of_id、resume_versions.restored_from_id、ai_runs.retry_of_id）
  在表内部还有父子关系，因此再按“被引用行先插入”做一次分层排序，避免同表内顺序错误。

为什么默认 dry-run：
- 迁移会写目标库；带 --replace 时还会清空目标库已有业务数据；
- 默认只读预览 + 必须显式 --yes 才写，给操作者两次确认机会，防止误连开发库/生产库；
- --dry-run 可与 --yes 同时使用，用于“已确认但只想再看一遍”的场景。

失败如何回滚：
- 数据复制（含 --replace 的删除）全部放在目标库的单个事务里；任一步失败自动 ROLLBACK，
  目标库回到本次执行前的状态；
- 脚本不会自动 DROP 目标库/表。若事务已经提交后才发现业务问题，按运维预案使用
  PostgreSQL 备份恢复，或把 DATABASE_URL 切回 SQLite（源库始终只读，且真实执行前已备份）；
- 不自动删除源库，迁移后源库保留为只读回滚副本。

安全与审计：
- 源 SQLite 以 mode=ro 只读打开；真实执行前用 SQLite backup API 生成一致性备份（含 WAL）；
- 日志只打印表名与行数，不打印简历/JD/联系方式等正文；
- 目标 URL 统一脱敏，不打印密码。
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

# 允许 `python scripts/migrate_sqlite_to_postgres.py` 直接导入 backend/app。
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

# 必须在导入 app 之前读取 shell 的 DATABASE_URL：
# app.core.config 会加载仓库根 .env（其中 DATABASE_URL 指向开发 SQLite），
# 若导入后再读会把开发库误当成迁移目标。
_ENV_DATABASE_URL = os.environ.get("DATABASE_URL", "")

import sqlalchemy as sa  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.db.session import Base  # noqa: E402
import app.models  # noqa: E402,F401  确保所有实体注册进 Base.metadata

DEFAULT_SOURCE = BACKEND_DIR / "career_studio.db"
BACKUP_DIR = BACKEND_DIR / "backups"
REQUIRED_SOURCE_REVISION = "0009"
# 0007 迁移会按固定 UUID 向每个目标库种入两套内置模板；模板是 MVP 固定数据，
# 用户不可编辑，复制前先清掉种子行，才能原样写入源库同 ID 的模板行。
SEED_TEMPLATE_TABLES = {"templates", "template_versions"}
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_REFUSED = 2


class MigrationError(RuntimeError):
    """迁移的可预期失败；exit_code 用于区分“校验失败”和“安全拒绝”。"""

    def __init__(self, message: str, exit_code: int = EXIT_ERROR) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def _log(message: str) -> None:
    """带时间戳的审计日志；调用方保证不传入密码或业务正文。"""
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def _mask_url(raw: str) -> str:
    """脱敏数据库 URL：隐藏 password 以及 query 中的敏感参数。"""
    try:
        url = make_url(raw)
    except Exception:
        return "<无法解析的数据库 URL>"
    if url.password:
        url = url.set(password="***")
    query = dict(url.query)
    for key in list(query):
        if any(token in key.lower() for token in ("password", "passwd", "secret", "token", "key")):
            query[key] = "***"
    if query != dict(url.query):
        url = url.set(query=query)
    return url.render_as_string(hide_password=True)


def _scrub_secrets(text: str, raw_url: str) -> str:
    """把异常文本里可能出现的密码替换掉，避免驱动回显连接串。"""
    try:
        password = make_url(raw_url).password
    except Exception:
        password = None
    if password:
        text = text.replace(password, "***")
        text = text.replace(quote(password, safe=""), "***")
    return text


def _safe_exception_message(exc: BaseException) -> str:
    """只保留数据库异常的类型与原始原因，绝不输出 SQL 绑定参数。

    SQLAlchemy 的 StatementError.__str__ 会带上整行参数（可能含简历/JD 正文），
    因此这里优先取 orig（DBAPI 异常），迁移日志只允许出现表名和错误码。
    """
    if isinstance(exc, sa.exc.StatementError) and exc.orig is not None:
        return f"{type(exc.orig).__name__}: {exc.orig}"
    if isinstance(exc, sa.exc.SQLAlchemyError):
        return f"{type(exc).__name__}: {getattr(exc, 'orig', exc)}"
    return f"{type(exc).__name__}: {exc}"


@contextmanager
def _without_database_url():
    """升级目标 schema 时临时移除 DATABASE_URL。

    alembic/env.py 会用环境变量 DATABASE_URL 覆盖配置里的 sqlalchemy.url；而
    app.core.config 已把仓库根 .env 的开发 SQLite 地址加载进 os.environ。
    若不临时移除，`alembic upgrade head` 会作用到开发库而不是 --target。
    这里只在升级调用期间移除，结束后恢复，不改变用户环境。
    """
    previous = os.environ.pop("DATABASE_URL", None)
    try:
        yield
    finally:
        if previous is not None:
            os.environ["DATABASE_URL"] = previous


def _is_sqlite(url: str) -> bool:
    return make_url(url).drivername.startswith("sqlite")


def _sqlite_path(url: str) -> Path | None:
    """从 sqlite URL 取文件路径；内存库/URI 形式返回 None。"""
    database = make_url(url).database
    if not database or database == ":memory:":
        return None
    if database.startswith("file:"):
        database = database[5:].split("?", 1)[0]
    return Path(database)


def _sqlite_readonly_url(path: Path) -> str:
    """生成 SQLite 只读 URI，确保迁移过程不会写源库。"""
    return f"sqlite:///file:{quote(path.as_posix(), safe='/:')}?mode=ro&uri=true"


def _make_engine(url: str, *, sqlite_foreign_keys: bool = False) -> sa.Engine:
    """创建迁移专用引擎；SQLite 目标显式开启外键，才能暴露孤儿行。"""
    kwargs: dict[str, Any] = {"poolclass": NullPool}
    if _is_sqlite(url):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = sa.create_engine(url, **kwargs)
    if _is_sqlite(url) and sqlite_foreign_keys:
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _connection_record):  # noqa: ANN001
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    return engine


def _alembic_config(target_url: str) -> Config:
    """构造 Alembic 配置；URL 中的 % 需要转义，避免 configparser 插值报错。"""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", target_url.replace("%", "%%"))
    return config


def _read_revision(conn: sa.Connection) -> str | None:
    """读取 alembic_version；目标库尚未初始化时返回 None。"""
    if not sa.inspect(conn).has_table("alembic_version"):
        return None
    return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()


def _table_counts(conn: sa.Connection, tables: list[sa.Table]) -> dict[str, int | None]:
    """逐表计数；目标库缺表时记 None，便于报告区分“0 行”和“无表”。"""
    inspector = sa.inspect(conn)
    counts: dict[str, int | None] = {}
    for table in tables:
        if inspector.has_table(table.name):
            counts[table.name] = conn.scalar(sa.select(sa.func.count()).select_from(table))
        else:
            counts[table.name] = None
    return counts


def _inspect_target(url: str, tables: list[sa.Table]) -> dict[str, Any]:
    """只读检查目标库：是否存在、Alembic 版本、每张表行数。

    对不存在的 SQLite 文件不建立连接，避免 dry-run 顺手创建空库。
    """
    if _is_sqlite(url):
        path = _sqlite_path(url)
        if path is not None and not path.exists():
            return {
                "exists": False,
                "version": None,
                "counts": {table.name: None for table in tables},
            }
        inspect_url = _sqlite_readonly_url(path) if path is not None else url
    else:
        inspect_url = url

    engine = _make_engine(inspect_url)
    try:
        with engine.connect() as conn:
            return {
                "exists": True,
                "version": _read_revision(conn),
                "counts": _table_counts(conn, tables),
            }
    finally:
        engine.dispose()


def _source_schema(source_conn: sa.Connection, tables: list[sa.Table]) -> dict[str, set[str]]:
    """读取源库实际列名，用于发现模型与源库的 schema 漂移。"""
    inspector = sa.inspect(source_conn)
    missing_tables = [table.name for table in tables if not inspector.has_table(table.name)]
    if missing_tables:
        raise MigrationError(
            f"源库缺少业务表 {missing_tables}；源库不是完整的 Alembic head schema",
            EXIT_REFUSED,
        )
    return {table.name: {column["name"] for column in inspector.get_columns(table.name)} for table in tables}


def _copy_columns(
    tables: list[sa.Table], source_columns: dict[str, set[str]]
) -> dict[str, list[sa.Column]]:
    """计算每张表可复制的列，并对源库 schema 漂移做显式审计。

    - 源库缺少可空列（或带 server_default 的列）：警告，目标写 NULL/默认值；
    - 源库缺少非空且无默认值的列：拒绝，避免插入时静默失败；
    - 源库多出目标 schema 没有的列：拒绝，避免在不知情的情况下丢列。
    """
    result: dict[str, list[sa.Column]] = {}
    for table in tables:
        actual = source_columns[table.name]
        missing = [column for column in table.columns if column.name not in actual]
        extra = sorted(actual - {column.name for column in table.columns})
        if extra:
            raise MigrationError(
                f"源表 {table.name} 存在目标 schema 没有的列 {extra}；"
                "源库 schema 与 Alembic head 不一致，请先核对后再迁移",
                EXIT_REFUSED,
            )
        for column in missing:
            if column.nullable or column.server_default is not None:
                _log(f"警告: 源表 {table.name} 缺少列 {column.name}，目标将写入 NULL/默认值")
            else:
                raise MigrationError(
                    f"源表 {table.name} 缺少非空列 {column.name} 且无默认值，无法安全迁移",
                    EXIT_REFUSED,
                )
        result[table.name] = [column for column in table.columns if column.name in actual]
    return result


def _backup_source(source_path: Path, source_counts: dict[str, int | None], tables: list[sa.Table]) -> Path:
    """用 SQLite backup API 生成一致性备份（会处理 WAL），并校验版本与行数。

    直接复制 .db 文件可能漏掉尚未 checkpoint 的 WAL 数据，因此不使用 shutil.copy。
    """
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = BACKUP_DIR / f"career_studio-pre-pg-{stamp}.db"
    index = 1
    while destination.exists():
        destination = BACKUP_DIR / f"career_studio-pre-pg-{stamp}-{index}.db"
        index += 1

    source_conn = sqlite3.connect(f"file:{quote(source_path.as_posix(), safe='/:')}?mode=ro", uri=True)
    backup_conn = sqlite3.connect(str(destination))
    try:
        source_conn.backup(backup_conn)
        # 源库是 WAL 模式，备份会继承 WAL 头；切成 DELETE 模式让备份成为单文件，
        # 避免后续只读校验或人工恢复时再生成 -wal/-shm 边车文件。
        backup_conn.execute("PRAGMA journal_mode=DELETE")
        quick_check = backup_conn.execute("PRAGMA quick_check").fetchone()
        if not quick_check or quick_check[0] != "ok":
            raise MigrationError(f"备份校验失败：quick_check={quick_check!r}")
        backup_conn.commit()
    finally:
        backup_conn.close()
        source_conn.close()

    # journal_mode 切换失败等极端情况下仍可能留下边车文件；备份目录只保留单文件。
    for suffix in ("-wal", "-shm"):
        sidecar = destination.with_name(destination.name + suffix)
        if sidecar.exists():
            sidecar.unlink()

    # 备份必须能独立打开，且版本/行数与源库一致，否则回滚副本不可信。
    check_conn = sqlite3.connect(f"file:{quote(destination.as_posix(), safe='/:')}?mode=ro", uri=True)
    try:
        version = check_conn.execute("SELECT version_num FROM alembic_version").fetchone()
        if not version or version[0] != REQUIRED_SOURCE_REVISION:
            raise MigrationError(f"备份校验失败：alembic 版本为 {version}，期望 {REQUIRED_SOURCE_REVISION}")
        for table in tables:
            expected = source_counts.get(table.name)
            if expected is None:
                continue
            actual = check_conn.execute(f'SELECT COUNT(*) FROM "{table.name}"').fetchone()[0]
            if actual != expected:
                raise MigrationError(
                    f"备份校验失败：{table.name} 源 {expected} 行、备份 {actual} 行"
                )
    finally:
        check_conn.close()

    size_mb = destination.stat().st_size / 1024 / 1024
    _log(f"源库备份完成: {destination}（{size_mb:.2f} MB，版本与行数校验通过）")
    return destination


def _order_self_references(
    table: sa.Table, rows: list[sa.RowMapping], copy_column_names: set[str]
) -> list[sa.RowMapping]:
    """按同表自引用关系排序，保证被引用行先插入。

    典型：resume_versions.restored_from_id 指向更早的版本；若按随机顺序插入，
    PostgreSQL 会立即报外键错误。用 Kahn 拓扑排序；出现环或孤儿引用时明确失败。
    """
    self_columns = [
        fk.parent.name
        for fk in table.foreign_keys
        if fk.column.table is table and fk.parent.name in copy_column_names
    ]
    if not self_columns:
        return rows

    primary_key = list(table.primary_key.columns)
    if len(primary_key) != 1:
        raise MigrationError(f"表 {table.name} 使用复合主键，脚本暂不支持自引用排序", EXIT_REFUSED)
    key_name = primary_key[0].name

    by_id: dict[Any, sa.RowMapping] = {}
    for row in rows:
        row_id = row[key_name]
        if row_id in by_id:
            raise MigrationError(f"源表 {table.name} 主键重复: {row_id}", EXIT_REFUSED)
        by_id[row_id] = row

    indegree = {row_id: 0 for row_id in by_id}
    children: dict[Any, list[Any]] = defaultdict(list)
    for row_id, row in by_id.items():
        for column in self_columns:
            parent_id = row[column]
            if parent_id is None:
                continue
            if parent_id not in by_id:
                raise MigrationError(
                    f"源表 {table.name}.{column}={parent_id} 引用的同表行不存在（孤儿行）",
                    EXIT_REFUSED,
                )
            indegree[row_id] += 1
            children[parent_id].append(row_id)

    queue = deque(row_id for row_id, degree in indegree.items() if degree == 0)
    ordered: list[sa.RowMapping] = []
    while queue:
        row_id = queue.popleft()
        ordered.append(by_id[row_id])
        for child_id in children[row_id]:
            indegree[child_id] -= 1
            if indegree[child_id] == 0:
                queue.append(child_id)

    if len(ordered) != len(rows):
        raise MigrationError(f"源表 {table.name} 的自引用存在环，无法确定插入顺序", EXIT_REFUSED)
    return ordered


def _normalize_row(row: sa.RowMapping, columns: list[sa.Column]) -> dict[str, Any]:
    """把 SQLite 的 naive datetime 标记为 UTC，避免 timestamptz 被按本地时区解释。

    SQLite 不保存时区；本项目所有时间由应用以 UTC 生成，因此补 UTC 时区是正确语义。
    JSON/布尔由 SQLAlchemy 类型自动转换，UUID 本身是字符串，无需改写。
    """
    payload: dict[str, Any] = {}
    for column in columns:
        value = row[column.name]
        if isinstance(value, datetime) and value.tzinfo is None and isinstance(column.type, sa.DateTime):
            value = value.replace(tzinfo=timezone.utc)
        payload[column.name] = value
    return payload


def _copy_table(
    table: sa.Table,
    columns: list[sa.Column],
    source_conn: sa.Connection,
    target_conn: sa.Connection,
    batch_size: int,
) -> int:
    """复制单表：源库只读 SELECT，目标库批量 INSERT；返回复制行数。"""
    statement = sa.select(*[table.c[column.name] for column in columns])
    try:
        rows = source_conn.execute(statement).mappings().all()
    except Exception as exc:  # noqa: BLE001
        raise MigrationError(f"读取源表 {table.name} 失败: {_safe_exception_message(exc)}") from exc
    ordered = _order_self_references(table, rows, {column.name for column in columns})

    for start in range(0, len(ordered), batch_size):
        batch = [_normalize_row(row, columns) for row in ordered[start : start + batch_size]]
        try:
            target_conn.execute(table.insert(), batch)
        except Exception as exc:  # noqa: BLE001
            raise MigrationError(f"写入目标表 {table.name} 失败: {_safe_exception_message(exc)}") from exc
    return len(ordered)


def _delete_target_data(target_conn: sa.Connection, tables: list[sa.Table], target_url: str) -> None:
    """--replace 时按 FK 逆序清空目标业务表；删除与复制在同一事务内。"""
    if _is_sqlite(target_url):
        # SQLite 的自引用表在逐行删除时可能立即报错，延迟到提交时统一检查。
        target_conn.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
    for table in reversed(tables):
        target_conn.execute(table.delete())
    _log("已按 --replace 清空目标业务表（删除操作与本次复制同事务，可回滚）")


def _clear_target_seed_templates(target_conn: sa.Connection, tables: list[sa.Table]) -> None:
    """清掉 0007 种入目标的固定模板行，避免与源库同 UUID 行主键冲突。

    只删 templates/template_versions，且按 template_versions -> templates 的
    逆 FK 顺序；随后仍由统一的复制流程按源库内容重建，不做任何内容替换。
    """
    for table in reversed(tables):
        if table.name in SEED_TEMPLATE_TABLES:
            target_conn.execute(table.delete())
    _log("已清空目标 0007 种子模板，准备按源库复制 templates/template_versions")


def _print_table_report(
    tables: list[sa.Table],
    source_counts: dict[str, int | None],
    target_counts: dict[str, int | None],
) -> None:
    """打印逐表行数报告；不输出任何业务字段内容。"""
    _log(f"{'表名':<24}{'源行数':>10}{'目标行数':>12}  目标状态")
    for table in tables:
        source = source_counts.get(table.name)
        target = target_counts.get(table.name)
        if target is None:
            status = "目标无此表"
        elif target == 0:
            status = "空"
        else:
            status = "已有数据"
        _log(f"{table.name:<24}{str(source):>10}{str(target):>12}  {status}")
    total = sum(value or 0 for value in source_counts.values())
    _log(f"合计: 源 {total} 行")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="SQLite -> PostgreSQL 数据迁移（默认 dry-run；真实写入需要 --yes）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python scripts/migrate_sqlite_to_postgres.py --target postgresql+psycopg://user:***@host/db\n"
            "  python scripts/migrate_sqlite_to_postgres.py --target postgresql+psycopg://user:***@host/db --yes\n"
            "  python scripts/migrate_sqlite_to_postgres.py --target ... --yes --replace\n"
        ),
    )
    parser.add_argument(
        "--source",
        default=str(DEFAULT_SOURCE),
        help=f"源 SQLite 文件路径（默认 {DEFAULT_SOURCE}）",
    )
    parser.add_argument(
        "--target",
        default=None,
        help="目标数据库 URL（postgresql+psycopg://...）；缺省读取 shell 环境变量 DATABASE_URL",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="强制只读预览，即使同时给了 --yes 也不写目标库",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="确认执行真实写入；未给此参数时行为等同 dry-run",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="目标已有业务数据时，先清空目标业务表再复制（危险，仅在确认后使用）",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="单次 INSERT 的行数（默认 500）",
    )
    args = parser.parse_args(argv)
    if args.batch_size < 1:
        parser.error("--batch-size 必须 >= 1")
    return args


def _resolve_target_url(args: argparse.Namespace) -> str:
    """目标 URL 只接受显式 --target 或 shell 的 DATABASE_URL，不读 .env 的开发库。"""
    raw = args.target or _ENV_DATABASE_URL
    if not raw:
        raise MigrationError(
            "缺少目标库：请用 --target 或 shell 环境变量 DATABASE_URL 指定 "
            "postgresql+psycopg://...（脚本不会把 .env 里的开发 SQLite 当目标）",
            EXIT_REFUSED,
        )
    # 项目依赖 psycopg v3；裸 postgresql:// 默认会找 psycopg2，这里统一到 +psycopg。
    if raw.startswith("postgresql://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql://") :]
    try:
        url = make_url(raw)
    except Exception as exc:
        raise MigrationError(f"无法解析目标 URL: {exc}", EXIT_REFUSED) from exc
    if not (url.drivername.startswith("sqlite") or url.drivername.startswith("postgresql")):
        raise MigrationError(f"不支持的目标方言: {url.drivername}（仅支持 sqlite/postgresql）", EXIT_REFUSED)
    return raw


def _ensure_source_is_safe(source_path: Path, target_url: str) -> None:
    """拒绝把目标指向源库自身，避免迁移把开发库当成目标写入。"""
    if not _is_sqlite(target_url):
        return
    target_path = _sqlite_path(target_url)
    if target_path is not None and target_path.resolve() == source_path.resolve():
        raise MigrationError("目标 URL 与源 SQLite 是同一个文件，拒绝执行", EXIT_REFUSED)


def _preflight_source(source_path: Path, tables: list[sa.Table]) -> tuple[dict[str, int | None], dict[str, set[str]], str]:
    """只读检查源库：文件存在、Alembic 版本 0009、各表可读并统计行数。"""
    if not source_path.is_file():
        raise MigrationError(f"源 SQLite 不存在: {source_path}", EXIT_REFUSED)
    engine = _make_engine(_sqlite_readonly_url(source_path))
    try:
        with engine.connect() as conn:
            revision = _read_revision(conn)
            if revision != REQUIRED_SOURCE_REVISION:
                raise MigrationError(
                    f"源库 Alembic 版本为 {revision!r}，要求 {REQUIRED_SOURCE_REVISION}；请先在源库执行 alembic upgrade head",
                    EXIT_REFUSED,
                )
            columns = _source_schema(conn, tables)
            # 源库若有 metadata 未定义的表，说明模型与库结构不一致；继续会静默漏表。
            known = {table.name for table in tables}
            actual = {
                row[0]
                for row in conn.execute(sa.text("SELECT name FROM sqlite_master WHERE type='table'"))
                if not row[0].startswith("sqlite_") and row[0] != "alembic_version"
            }
            unknown = sorted(actual - known)
            if unknown:
                raise MigrationError(
                    f"源库存在目标 schema 未定义的业务表 {unknown}；继续会漏迁数据，请先核对模型与源库版本",
                    EXIT_REFUSED,
                )
            counts = _table_counts(conn, tables)
            return counts, columns, revision
    finally:
        engine.dispose()


def _execute_migration(
    args: argparse.Namespace,
    target_url: str,
    tables: list[sa.Table],
    source_counts: dict[str, int | None],
    copy_columns: dict[str, list[sa.Column]],
    head: str,
) -> int:
    """真实迁移：预检 -> 备份源库 -> 升级目标 schema -> 单事务复制 -> 校验。"""
    # 1. 写目标前先检查已有业务数据；默认拒绝，避免误覆盖。
    state = _inspect_target(target_url, tables)
    existing = {
        name: count
        for name, count in state["counts"].items()
        if count and name not in SEED_TEMPLATE_TABLES
    }
    if existing and not args.replace:
        details = ", ".join(f"{name}={count}" for name, count in existing.items())
        raise MigrationError(
            f"目标库已有业务数据（{details}），默认拒绝覆盖；确认后使用 --replace",
            EXIT_REFUSED,
        )
    if existing and args.replace:
        _log("警告: --replace 将清空目标库以下业务表的数据: " + ", ".join(existing))
        _log("警告: 目标库本身没有自动备份；如需回滚，请自行保留 PostgreSQL 备份")

    # 2. 任何目标写入之前先备份源库，保证始终有可回滚的 SQLite 副本。
    _backup_source(args.source_path, source_counts, tables)

    # 3. 目标 schema 只由 Alembic 负责；数据复制不建表。
    # env.py 会优先读 shell 的 DATABASE_URL；升级期间临时移除，避免
    # schema 被升到 .env 里的开发 SQLite（目标库仍是空库）。
    _log(f"升级目标 schema 到 head={head} ...")
    with _without_database_url():
        command.upgrade(_alembic_config(target_url), "head")

    target_engine = _make_engine(target_url, sqlite_foreign_keys=True)
    source_engine = _make_engine(_sqlite_readonly_url(args.source_path))
    try:
        with source_engine.connect() as source_conn:
            with target_engine.begin() as target_conn:
                if args.replace:
                    _delete_target_data(target_conn, tables, target_url)
                else:
                    _clear_target_seed_templates(target_conn, tables)

                for table in tables:
                    copied = _copy_table(
                        table,
                        copy_columns[table.name],
                        source_conn=source_conn,
                        target_conn=target_conn,
                        batch_size=args.batch_size,
                    )
                    _log(f"复制 {table.name}: {copied} 行")

                # 事务内先校验一次：不一致就回滚，目标库不会留下半份数据。
                actual_counts = _table_counts(target_conn, tables)
                mismatched = {
                    name: (source_counts[name], actual_counts[name])
                    for name in source_counts
                    if source_counts[name] != actual_counts[name]
                }
                if mismatched:
                    details = ", ".join(f"{name}: 源 {src} / 目标 {dst}" for name, (src, dst) in mismatched.items())
                    raise MigrationError(f"复制后行数校验失败，已回滚: {details}", EXIT_ERROR)
    finally:
        source_engine.dispose()
        target_engine.dispose()

    # 4. 提交后再做一次独立校验（新连接），确认落库结果与版本。
    _log("提交完成，开始逐表复核 ...")
    final = _inspect_target(target_url, tables)
    mismatched = {
        name: (source_counts[name], final["counts"][name])
        for name in source_counts
        if source_counts[name] != final["counts"][name]
    }
    if mismatched:
        details = ", ".join(f"{name}: 源 {src} / 目标 {dst}" for name, (src, dst) in mismatched.items())
        raise MigrationError(f"迁移后行数校验失败: {details}", EXIT_ERROR)
    if final["version"] != head:
        raise MigrationError(
            f"目标 Alembic 版本为 {final['version']!r}，期望 head={head!r}",
            EXIT_ERROR,
        )

    _print_table_report(tables, source_counts, final["counts"])
    _log(f"迁移成功：{len(tables)} 张业务表行数一致，目标 Alembic 版本 {final['version']}")
    _log("源 SQLite 未删除、未修改；回滚时切回 SQLite 或使用本次备份")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """脚本入口；返回 0 成功，1 运行/校验失败，2 安全拒绝。"""
    global _ACTIVE_TARGET_URL
    args = _parse_args(argv)
    args.source_path = Path(args.source).expanduser().resolve()
    target_url = _resolve_target_url(args)
    _ACTIVE_TARGET_URL = target_url
    _ensure_source_is_safe(args.source_path, target_url)

    # templates/template_versions 由 0007 迁移按固定 UUID 种入目标；复制前先清掉
    # 这些种子行，再按源库原样复制，避免同 UUID 主键冲突。
    tables = [table for table in Base.metadata.sorted_tables if table.name != "alembic_version"]
    config = _alembic_config(target_url)
    head = ScriptDirectory.from_config(config).get_current_head()
    if head != REQUIRED_SOURCE_REVISION:
        raise MigrationError(
            f"代码 Alembic head 为 {head!r}，脚本按 {REQUIRED_SOURCE_REVISION} 编写；"
            "新增迁移后请复核本脚本再执行",
            EXIT_REFUSED,
        )

    effective_dry_run = args.dry_run or not args.yes
    _log(f"模式: {'dry-run（不写目标库）' if effective_dry_run else 'EXECUTE（真实写入）'}")
    _log(f"源: {args.source_path}")
    _log(f"目标: {_mask_url(target_url)}")

    source_counts, source_columns, source_revision = _preflight_source(args.source_path, tables)
    copy_columns = _copy_columns(tables, source_columns)
    _log(f"源库 Alembic 版本: {source_revision}；业务表 {len(tables)} 张，共 {sum(v or 0 for v in source_counts.values())} 行")
    _log("FK 复制顺序: " + " -> ".join(table.name for table in tables))

    if effective_dry_run:
        target_state = _inspect_target(target_url, tables)
        _log(f"目标状态: {'已存在' if target_state['exists'] else '不存在（执行时创建）'}；Alembic 版本: {target_state['version']!r}；head={head!r}")
        _print_table_report(tables, source_counts, target_state["counts"])
        if any(count for name, count in target_state["counts"].items() if count and name not in SEED_TEMPLATE_TABLES):
            if args.replace:
                _log("警告: 目标已有业务数据；已给 --replace，真实执行会先清空这些表")
            else:
                _log("警告: 目标已有业务数据；真实执行需 --replace（会清空目标业务表）")
        _log("dry-run 结束：未写目标库、未创建备份。确认后加 --yes 执行。")
        return EXIT_OK

    return _execute_migration(args, target_url, tables, source_counts, copy_columns, head)


# 供顶层异常处理脱敏使用；main 解析出目标 URL 后立即赋值。
_ACTIVE_TARGET_URL = ""


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MigrationError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        raise SystemExit(exc.exit_code)
    except KeyboardInterrupt:
        print("已中断：目标事务未提交的部分已回滚", file=sys.stderr)
        raise SystemExit(130)
    except Exception as exc:  # noqa: BLE001
        message = _scrub_secrets(_safe_exception_message(exc), _ACTIVE_TARGET_URL)
        print(f"未预期错误: {message}", file=sys.stderr)
        raise SystemExit(EXIT_ERROR)
