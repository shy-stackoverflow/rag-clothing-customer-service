"""
SQLite 连接与初始化：使用标准库 sqlite3，所有写操作通过参数化查询完成。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Generator

from app import settings

_SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "sql" / "schema.sql"


def get_connection() -> sqlite3.Connection:
    """返回连接；已启用 WAL 与缓存，适合 FastAPI 多线程。"""
    Path(settings.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.DATABASE_PATH, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # 读多写少场景：降低锁竞争、提升吞吐
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA cache_size = -64000")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA mmap_size = 268435456")
    return conn


def init_database(force_sql: str | None = None) -> None:
    """执行建表脚本；若库已存在则幂等跳过已存在表。"""
    sql = force_sql or _SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection()
    try:
        conn.executescript(sql)
        conn.commit()
    finally:
        conn.close()


def connection_context() -> Generator[sqlite3.Connection, None, None]:
    """用于 with 语句的短生命周期连接。"""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
