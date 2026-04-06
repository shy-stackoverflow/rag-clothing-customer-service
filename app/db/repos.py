"""
业务数据访问层：全部使用参数化 SQL，事务保证一致性。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

import bcrypt

from app.db.database import get_connection
from app.db.field_crypto import FieldCrypto


@dataclass
class UserRow:
    user_id: int
    username: str
    phone: Optional[str]
    address: Optional[str]
    created_at: str


def _bcrypt_hash(password: str) -> bytes:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())


def verify_password(password: str, password_hash: bytes) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash)


def create_user(
    conn: sqlite3.Connection,
    crypto: FieldCrypto,
    *,
    username: str,
    password: str,
    phone: Optional[str] = None,
    address: Optional[str] = None,
) -> int:
    """注册新用户，返回 user_id。"""
    ph = crypto.encrypt(phone)
    ad = crypto.encrypt(address)
    pw = _bcrypt_hash(password)
    cur = conn.execute(
        """
        INSERT INTO users (username, password_hash, phone_enc, address_enc)
        VALUES (?, ?, ?, ?)
        """,
        (username, pw, ph, ad),
    )
    uid = int(cur.lastrowid)
    conn.execute(
        """
        INSERT OR IGNORE INTO wallet (user_id, balance, updated_at)
        VALUES (?, 0, datetime('now', 'localtime'))
        """,
        (uid,),
    )
    conn.commit()
    return uid


def get_user_by_username(conn: sqlite3.Connection, username: str) -> Optional[tuple[int, bytes]]:
    """返回 (user_id, password_hash)，用于登录校验。"""
    row = conn.execute(
        "SELECT user_id, password_hash FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if not row:
        return None
    return int(row[0]), row[1]


def get_user_profile(conn: sqlite3.Connection, crypto: FieldCrypto, user_id: int) -> Optional[UserRow]:
    row = conn.execute(
        """
        SELECT user_id, username, phone_enc, address_enc, created_at
        FROM users WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    if not row:
        return None
    return UserRow(
        user_id=int(row[0]),
        username=row[1],
        phone=crypto.decrypt(row[2]),
        address=crypto.decrypt(row[3]),
        created_at=row[4],
    )


def list_products(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT p.product_id, p.name, p.category, p.price, p.description, p.stock, p.image,
               COALESCE(i.stock_quantity, p.stock) AS inv_qty
        FROM products p
        LEFT JOIN inventory i ON i.product_id = p.product_id
        ORDER BY p.product_id
        """
    ).fetchall()
    return [dict(r) for r in rows]


def search_products(
    conn: sqlite3.Connection,
    *,
    keyword: str = "",
    limit: int = 15,
) -> list[dict[str, Any]]:
    """按名称/品类/简介关键词搜索商品；keyword 为空时返回店内列表前若干条。"""
    kw = (keyword or "").strip()
    if not kw:
        rows = conn.execute(
            """
            SELECT p.product_id, p.name, p.category, p.price, p.description, p.stock, p.image,
                   COALESCE(i.stock_quantity, p.stock) AS inv_qty
            FROM products p
            LEFT JOIN inventory i ON i.product_id = p.product_id
            ORDER BY p.product_id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    else:
        like = f"%{kw}%"
        rows = conn.execute(
            """
            SELECT p.product_id, p.name, p.category, p.price, p.description, p.stock, p.image,
                   COALESCE(i.stock_quantity, p.stock) AS inv_qty
            FROM products p
            LEFT JOIN inventory i ON i.product_id = p.product_id
            WHERE p.name LIKE ? OR p.category LIKE ? OR IFNULL(p.description, '') LIKE ?
            ORDER BY p.product_id
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def upsert_product(
    conn: sqlite3.Connection,
    *,
    product_id: Optional[int],
    name: str,
    category: str,
    price: float,
    description: str,
    stock: int,
    image: Optional[str] = None,
) -> int:
    """新增或更新商品，并同步 inventory 表。"""
    if product_id is None:
        cur = conn.execute(
            """
            INSERT INTO products (name, category, price, description, stock, image)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, category, price, description, stock, image),
        )
        pid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO inventory (product_id, stock_quantity, last_updated)
            VALUES (?, ?, ?)
            """,
            (pid, stock, datetime.now().isoformat(timespec="seconds")),
        )
    else:
        conn.execute(
            """
            UPDATE products SET name=?, category=?, price=?, description=?, stock=?, image=?
            WHERE product_id=?
            """,
            (name, category, price, description, stock, image, product_id),
        )
        conn.execute(
            """
            INSERT INTO inventory (product_id, stock_quantity, last_updated)
            VALUES (?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                stock_quantity=excluded.stock_quantity,
                last_updated=excluded.last_updated
            """,
            (product_id, stock, datetime.now().isoformat(timespec="seconds")),
        )
        pid = product_id
    conn.commit()
    return pid


def delete_product(conn: sqlite3.Connection, product_id: int) -> bool:
    """删除商品（若存在订单引用则外键约束会失败）。"""
    try:
        conn.execute("DELETE FROM inventory WHERE product_id = ?", (product_id,))
        cur = conn.execute("DELETE FROM products WHERE product_id = ?", (product_id,))
        conn.commit()
        return cur.rowcount > 0
    except sqlite3.IntegrityError:
        conn.rollback()
        return False


def place_order_tx(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    product_id: int,
    quantity: int,
    address_id: Optional[int] = None,
    on_notify: Optional[Callable[[dict[str, Any]], None]] = None,
) -> tuple[bool, str]:
    """
    下单：校验钱包余额、扣减库存与余额、写订单与购买记录；可选回调通知管理员。
    """
    from app.db import repos_extended as rex

    if quantity <= 0:
        return False, "数量必须为正整数。"
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT COALESCE(i.stock_quantity, p.stock) AS sq, p.name, p.price
            FROM products p
            LEFT JOIN inventory i ON i.product_id = p.product_id
            WHERE p.product_id = ?
            """,
            (product_id,),
        ).fetchone()
        if not row:
            conn.rollback()
            return False, "商品不存在。"
        stock_qty = int(row[0])
        pname = row[1]
        price = float(row[2])
        if stock_qty < quantity:
            conn.rollback()
            return False, f"库存不足：当前可售 {stock_qty} 件。"
        total_amount = price * quantity
        rex.ensure_wallet(conn, user_id)
        bal_row = conn.execute("SELECT balance FROM wallet WHERE user_id = ?", (user_id,)).fetchone()
        balance = float(bal_row[0]) if bal_row else 0.0
        if balance < total_amount:
            conn.rollback()
            return False, f"余额不足：需要 ¥{total_amount:.2f}，当前 ¥{balance:.2f}。请先充值。"
        conn.execute(
            "UPDATE wallet SET balance = balance - ?, updated_at = ? WHERE user_id = ?",
            (total_amount, datetime.now().isoformat(timespec="seconds"), user_id),
        )
        new_stock = stock_qty - quantity
        conn.execute(
            "UPDATE products SET stock = ? WHERE product_id = ?",
            (new_stock, product_id),
        )
        conn.execute(
            """
            INSERT INTO inventory (product_id, stock_quantity, last_updated)
            VALUES (?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                stock_quantity=excluded.stock_quantity,
                last_updated=excluded.last_updated
            """,
            (product_id, new_stock, datetime.now().isoformat(timespec="seconds")),
        )
        try:
            cur = conn.execute(
                """
                INSERT INTO orders (user_id, product_id, quantity, status, total_amount, address_id)
                VALUES (?, ?, ?, 'paid', ?, ?)
                """,
                (user_id, product_id, quantity, total_amount, address_id),
            )
        except sqlite3.OperationalError:
            cur = conn.execute(
                """
                INSERT INTO orders (user_id, product_id, quantity, status)
                VALUES (?, ?, ?, 'paid')
                """,
                (user_id, product_id, quantity),
            )
        oid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO purchase_records (user_id, product_id, purchase_time)
            VALUES (?, ?, ?)
            """,
            (user_id, product_id, datetime.now().isoformat(timespec="seconds")),
        )
        uname_row = conn.execute(
            "SELECT username FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        uname = uname_row[0] if uname_row else ""
        rex.insert_admin_message(
            conn,
            msg_type="purchase",
            user_id=user_id,
            username=uname,
            order_id=oid,
            product_name=pname,
            quantity=quantity,
            amount=total_amount,
            extra={"address_id": address_id},
        )
        if on_notify:
            on_notify(
                {
                    "type": "purchase",
                    "user_id": user_id,
                    "username": uname,
                    "order_id": oid,
                    "product_name": pname,
                    "quantity": quantity,
                    "amount": total_amount,
                }
            )
        conn.commit()
        return True, f"订单已创建，订单号：{oid}（商品：{pname}，数量：{quantity}，金额 ¥{total_amount:.2f}）"
    except Exception as e:
        conn.rollback()
        return False, f"下单失败：{e}"


def return_order_tx(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    order_id: int,
    on_notify: Optional[Callable[[dict[str, Any]], None]] = None,
) -> tuple[bool, str]:
    """退货：退款至钱包、恢复库存并将订单状态置为 returned。"""
    from app.db import repos_extended as rex

    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT o.user_id, o.product_id, o.quantity, o.status, p.name, p.price,
                   COALESCE(o.total_amount, o.quantity * p.price) AS amt
            FROM orders o
            JOIN products p ON p.product_id = o.product_id
            WHERE o.order_id = ?
            """,
            (order_id,),
        ).fetchone()
        if not row:
            conn.rollback()
            return False, "订单不存在。"
        if int(row[0]) != user_id:
            conn.rollback()
            return False, "无权操作该订单。"
        if row[3] == "returned":
            conn.rollback()
            return False, "该订单已退货。"
        if row[3] not in ("paid", "pending"):
            conn.rollback()
            return False, f"当前状态不可退货：{row[3]}"
        pid = int(row[1])
        qty = int(row[2])
        pname = row[4]
        refund = float(row[6])
        conn.execute(
            "UPDATE orders SET status = 'returned' WHERE order_id = ?",
            (order_id,),
        )
        rex.ensure_wallet(conn, user_id)
        conn.execute(
            "UPDATE wallet SET balance = balance + ?, updated_at = ? WHERE user_id = ?",
            (refund, datetime.now().isoformat(timespec="seconds"), user_id),
        )
        pr = conn.execute(
            "SELECT stock FROM products WHERE product_id = ?", (pid,)
        ).fetchone()
        if not pr:
            conn.rollback()
            return False, "关联商品不存在。"
        new_stock = int(pr[0]) + qty
        conn.execute(
            "UPDATE products SET stock = ? WHERE product_id = ?",
            (new_stock, pid),
        )
        conn.execute(
            """
            INSERT INTO inventory (product_id, stock_quantity, last_updated)
            VALUES (?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                stock_quantity=excluded.stock_quantity,
                last_updated=excluded.last_updated
            """,
            (pid, new_stock, datetime.now().isoformat(timespec="seconds")),
        )
        uname_row = conn.execute(
            "SELECT username FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        uname = uname_row[0] if uname_row else ""
        rex.insert_admin_message(
            conn,
            msg_type="return",
            user_id=user_id,
            username=uname,
            order_id=order_id,
            product_name=pname,
            quantity=qty,
            amount=refund,
        )
        if on_notify:
            on_notify(
                {
                    "type": "return",
                    "user_id": user_id,
                    "username": uname,
                    "order_id": order_id,
                    "product_name": pname,
                    "quantity": qty,
                    "amount": refund,
                }
            )
        conn.commit()
        return True, f"订单 {order_id} 已退货，已退款 ¥{refund:.2f} 至钱包，库存已恢复 {qty} 件。"
    except Exception as e:
        conn.rollback()
        return False, f"退货失败：{e}"


def get_order_status(conn: sqlite3.Connection, *, user_id: int, order_id: int) -> Optional[str]:
    row = conn.execute(
        "SELECT user_id, status FROM orders WHERE order_id = ?",
        (order_id,),
    ).fetchone()
    if not row:
        return None
    if int(row[0]) != user_id:
        return "无权查看该订单。"
    return str(row[1])


def recommend_products_for_user(conn: sqlite3.Connection, user_id: int, limit: int = 5) -> list[dict[str, Any]]:
    """基于购买记录：同类别热门商品 + 用户未买过。"""
    rows = conn.execute(
        """
        WITH bought AS (SELECT DISTINCT product_id FROM purchase_records WHERE user_id = ?)
        SELECT p.product_id, p.name, p.category, p.price, p.description
        FROM products p
        JOIN purchase_records pr ON pr.product_id = p.product_id
        WHERE pr.user_id != ? AND p.category IN (
            SELECT DISTINCT p2.category FROM purchase_records pr2
            JOIN products p2 ON p2.product_id = pr2.product_id
            WHERE pr2.user_id = ? AND p2.category IS NOT NULL AND p2.category != ''
        )
        AND p.product_id NOT IN (SELECT product_id FROM bought)
        GROUP BY p.product_id
        ORDER BY COUNT(*) DESC
        LIMIT ?
        """,
        (user_id, user_id, user_id, limit),
    ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    # 冷启动：推荐库存最多的商品
    rows = conn.execute(
        """
        SELECT p.product_id, p.name, p.category, p.price, p.description
        FROM products p
        LEFT JOIN inventory i ON i.product_id = p.product_id
        WHERE p.product_id NOT IN (
            SELECT product_id FROM purchase_records WHERE user_id = ?
        )
        ORDER BY COALESCE(i.stock_quantity, p.stock) DESC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def seed_demo_data(conn: sqlite3.Connection) -> None:
    """插入演示商品（若表为空）。"""
    n = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if n > 0:
        return
    demos = [
        ("休闲T恤", "上装", 99.0, "纯棉基础款", 50),
        ("牛仔裤", "下装", 199.0, "修身直筒", 30),
        ("运动外套", "上装", 299.0, "防风透气", 20),
    ]
    for name, cat, price, desc, stock in demos:
        upsert_product(conn, product_id=None, name=name, category=cat, price=price, description=desc, stock=stock)
