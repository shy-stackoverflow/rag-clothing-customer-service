"""
应用配置：从环境变量读取敏感信息，避免硬编码。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（含 rag.py、chroma_db 等）
PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


def _get(key: str, default: str | None = None) -> str | None:
    return os.getenv(key, default)


# 数据库
DATABASE_PATH: str = _get("DATABASE_PATH") or str(PROJECT_ROOT / "data" / "app.db")

# 字段加密（Fernet 密钥，须为 cryptography.fernet 合法 key）
FIELD_ENCRYPTION_KEY: str | None = _get("FIELD_ENCRYPTION_KEY")

# 管理员（单账号）
ADMIN_USERNAME: str = _get("ADMIN_USERNAME") or "admin"
ADMIN_PASSWORD: str = _get("ADMIN_PASSWORD") or "change-me-in-production"

# DashScope / 通义
DASHSCOPE_API_KEY: str | None = _get("DASHSCOPE_API_KEY") or _get("API_KEY")
