"""
用户注册与登录：密码 bcrypt，手机号与地址 AES 存储。
"""

from __future__ import annotations

from typing import Optional

from app.db.database import get_connection
from app.db.field_crypto import FieldCrypto
from app.db import repos


def register_user(
    *,
    username: str,
    password: str,
    phone: Optional[str] = None,
    address: Optional[str] = None,
    crypto: FieldCrypto,
) -> tuple[bool, str]:
    """返回 (是否成功, 消息)。"""
    conn = get_connection()
    try:
        existing = repos.get_user_by_username(conn, username)
        if existing:
            return False, "用户名已存在。"
        uid = repos.create_user(
            conn,
            crypto,
            username=username,
            password=password,
            phone=phone,
            address=address,
        )
        return True, f"注册成功，您的用户编号为 {uid}，请妥善保管。"
    except Exception as e:
        return False, f"注册失败：{e}"
    finally:
        conn.close()


def login_user(
    *,
    username: str,
    password: str,
) -> tuple[Optional[int], str]:
    """返回 (user_id 或 None, 消息)。"""
    conn = get_connection()
    try:
        row = repos.get_user_by_username(conn, username)
        if not row:
            return None, "用户名或密码错误。"
        uid, pw_hash = row
        if not repos.verify_password(password, pw_hash):
            return None, "用户名或密码错误。"
        return uid, "登录成功。"
    finally:
        conn.close()
