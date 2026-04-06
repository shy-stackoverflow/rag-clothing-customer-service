"""
数据库增量迁移：执行 migration_v2 及 SQLite 列扩展（容错）。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.db.database import get_connection

_ROOT = Path(__file__).resolve().parent.parent.parent
_MIGRATION_SQL = _ROOT / "sql" / "migration_v2.sql"
_MIGRATION_V3_CHAT = _ROOT / "sql" / "migration_v3_chat.sql"


def _try_execute(conn: sqlite3.Connection, sql: str) -> None:
    try:
        conn.execute(sql)
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()


def run_migrations() -> None:
    """幂等迁移。"""
    if _MIGRATION_SQL.exists():
        conn = get_connection()
        try:
            conn.executescript(_MIGRATION_SQL.read_text(encoding="utf-8"))
            conn.commit()
        finally:
            conn.close()

    if _MIGRATION_V3_CHAT.exists():
        conn = get_connection()
        try:
            conn.executescript(_MIGRATION_V3_CHAT.read_text(encoding="utf-8"))
            conn.commit()
        finally:
            conn.close()

    conn = get_connection()
    try:
        _try_execute(conn, "ALTER TABLE products ADD COLUMN image TEXT")
        _try_execute(conn, "ALTER TABLE orders ADD COLUMN total_amount REAL")
        _try_execute(conn, "ALTER TABLE orders ADD COLUMN address_id INTEGER")
        # 历史用户补钱包
        conn.execute(
            """
            INSERT INTO wallet (user_id, balance, updated_at)
            SELECT user_id, 0, datetime('now', 'localtime') FROM users
            WHERE user_id NOT IN (SELECT user_id FROM wallet)
            """
        )
        conn.commit()
    finally:
        conn.close()
