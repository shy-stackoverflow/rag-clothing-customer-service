"""
应用启动时初始化：建库、演示数据、工作目录。
"""

from __future__ import annotations

import os
from pathlib import Path

from app.db.database import get_connection, init_database
from app.db.migrate import run_migrations
from app.db import repos

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def ensure_cwd() -> None:
    """保证相对路径（chroma_db、chat_history）指向项目根目录。"""
    os.chdir(PROJECT_ROOT)


def ensure_app_ready() -> None:
    """创建 SQLite 表并写入演示商品（若为空）。"""
    ensure_cwd()
    init_database()
    run_migrations()
    conn = get_connection()
    try:
        repos.seed_demo_data(conn)
    finally:
        conn.close()
