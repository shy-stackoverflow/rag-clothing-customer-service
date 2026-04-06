"""
扩展仓储：钱包、地址、管理员消息、订单预览、商品分页。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, Callable, Optional

from app.db.field_crypto import FieldCrypto


def ensure_wallet(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO wallet (user_id, balance, updated_at)
        VALUES (?, 0, datetime('now', 'localtime'))
        """,
        (user_id,),
    )


def get_wallet_balance(conn: sqlite3.Connection, user_id: int) -> float:
    ensure_wallet(conn, user_id)
    conn.commit()
    row = conn.execute("SELECT balance FROM wallet WHERE user_id = ?", (user_id,)).fetchone()
    return float(row[0]) if row else 0.0


def wallet_recharge(conn: sqlite3.Connection, user_id: int, amount: float) -> tuple[bool, str]:
    if amount <= 0:
        return False, "充值金额须大于 0。"
    ensure_wallet(conn, user_id)
    conn.execute(
        """
        UPDATE wallet SET balance = balance + ?, updated_at = ?
        WHERE user_id = ?
        """,
        (amount, datetime.now().isoformat(timespec="seconds"), user_id),
    )
    conn.commit()
    return True, f"充值成功，当前余额：{get_wallet_balance(conn, user_id):.2f}"


def mask_phone(phone: Optional[str]) -> str:
    if not phone or len(phone) < 7:
        return "—"
    return phone[:3] + "****" + phone[-4:]


def list_user_orders(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT o.order_id, o.quantity, o.status, o.created_at,
               COALESCE(o.total_amount, o.quantity * p.price) AS amount,
               p.name AS product_name, p.price
        FROM orders o
        JOIN products p ON p.product_id = o.product_id
        WHERE o.user_id = ?
        ORDER BY o.order_id DESC
        """,
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def list_addresses(conn: sqlite3.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT address_id, receiver_name, phone, province, city, district, detail, is_default
        FROM addresses WHERE user_id = ? ORDER BY is_default DESC, address_id DESC
        """,
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def insert_address(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    receiver_name: str,
    phone: str,
    province: str,
    city: str,
    district: str,
    detail: str,
    is_default: int = 0,
) -> int:
    if is_default:
        conn.execute("UPDATE addresses SET is_default = 0 WHERE user_id = ?", (user_id,))
    cur = conn.execute(
        """
        INSERT INTO addresses (user_id, receiver_name, phone, province, city, district, detail, is_default)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, receiver_name, phone, province, city, district, detail, is_default),
    )
    conn.commit()
    return int(cur.lastrowid)


def update_address(
    conn: sqlite3.Connection,
    user_id: int,
    address_id: int,
    *,
    receiver_name: str,
    phone: str,
    province: str,
    city: str,
    district: str,
    detail: str,
    is_default: int = 0,
) -> bool:
    row = conn.execute(
        "SELECT user_id FROM addresses WHERE address_id = ?", (address_id,)
    ).fetchone()
    if not row or int(row[0]) != user_id:
        return False
    if is_default:
        conn.execute("UPDATE addresses SET is_default = 0 WHERE user_id = ?", (user_id,))
    conn.execute(
        """
        UPDATE addresses SET receiver_name=?, phone=?, province=?, city=?, district=?, detail=?, is_default=?
        WHERE address_id = ? AND user_id = ?
        """,
        (receiver_name, phone, province, city, district, detail, is_default, address_id, user_id),
    )
    conn.commit()
    return True


def delete_address(conn: sqlite3.Connection, user_id: int, address_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM addresses WHERE address_id = ? AND user_id = ?",
        (address_id, user_id),
    )
    conn.commit()
    return cur.rowcount > 0


def insert_admin_message(
    conn: sqlite3.Connection,
    *,
    msg_type: str,
    user_id: int,
    username: str,
    order_id: Optional[int],
    product_name: str,
    quantity: int,
    amount: float,
    extra: Optional[dict] = None,
) -> int:
    content = json.dumps(extra or {}, ensure_ascii=False)
    cur = conn.execute(
        """
        INSERT INTO admin_messages (type, user_id, username, order_id, product_name, quantity, amount, content, is_read)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        """,
        (msg_type, user_id, username, order_id, product_name, quantity, amount, content),
    )
    return int(cur.lastrowid)


def list_admin_messages(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT * FROM admin_messages ORDER BY message_id DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def count_unread_admin_messages(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM admin_messages WHERE is_read = 0"
    ).fetchone()
    return int(row[0]) if row else 0


def mark_admin_messages_read(conn: sqlite3.Connection, message_ids: Optional[list[int]] = None) -> None:
    if message_ids:
        placeholders = ",".join("?" * len(message_ids))
        conn.execute(
            f"UPDATE admin_messages SET is_read = 1 WHERE message_id IN ({placeholders})",
            message_ids,
        )
    else:
        conn.execute("UPDATE admin_messages SET is_read = 1")
    conn.commit()


def product_main_image(conn: sqlite3.Connection, product_id: int) -> Optional[str]:
    row = conn.execute(
        """
        SELECT image_url FROM product_images WHERE product_id = ? AND is_main = 1 LIMIT 1
        """,
        (product_id,),
    ).fetchone()
    if row:
        return row[0]
    row = conn.execute("SELECT image FROM products WHERE product_id = ?", (product_id,)).fetchone()
    return row[0] if row and row[0] else None


def list_products_page(
    conn: sqlite3.Connection,
    *,
    page: int = 1,
    page_size: int = 12,
    category: Optional[str] = None,
) -> tuple[list[dict[str, Any]], int]:
    off = (page - 1) * page_size
    params: list[Any] = []
    where = "1=1"
    if category:
        where += " AND p.category = ?"
        params.append(category)
    total = conn.execute(
        f"SELECT COUNT(*) FROM products p WHERE {where}", params
    ).fetchone()[0]
    params.extend([page_size, off])
    rows = conn.execute(
        f"""
        SELECT p.product_id, p.name, p.category, p.price, p.description, p.stock, p.image,
               COALESCE(i.stock_quantity, p.stock) AS inv_qty
        FROM products p
        LEFT JOIN inventory i ON i.product_id = p.product_id
        WHERE {where}
        ORDER BY p.product_id
        LIMIT ? OFFSET ?
        """,
        params,
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["image_url"] = d.get("image") or product_main_image(conn, int(d["product_id"]))
        d["in_stock"] = int(d.get("inv_qty") or 0) > 0
        items.append(d)
    return items, int(total)


def get_product_detail(conn: sqlite3.Connection, product_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute(
        """
        SELECT p.*, COALESCE(i.stock_quantity, p.stock) AS inv_qty
        FROM products p
        LEFT JOIN inventory i ON i.product_id = p.product_id
        WHERE p.product_id = ?
        """,
        (product_id,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["image_url"] = d.get("image") or product_main_image(conn, product_id)
    imgs = conn.execute(
        "SELECT image_url, is_main FROM product_images WHERE product_id = ? ORDER BY is_main DESC",
        (product_id,),
    ).fetchall()
    d["images"] = [{"url": x[0], "is_main": x[1]} for x in imgs]
    d["in_stock"] = int(d.get("inv_qty") or 0) > 0
    return d


def build_purchase_preview(
    conn: sqlite3.Connection,
    user_id: int,
    product_id: int,
    quantity: int,
) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT p.name, p.price, p.stock, COALESCE(i.stock_quantity, p.stock) AS inv,
               p.image
        FROM products p
        LEFT JOIN inventory i ON i.product_id = p.product_id
        WHERE p.product_id = ?
        """,
        (product_id,),
    ).fetchone()
    if not row:
        return {"ok": False, "error": "商品不存在"}
    name, price, _st, inv, img = row[0], float(row[1]), row[2], int(row[3]), row[4]
    inv_qty = inv
    if inv_qty < quantity:
        return {"ok": False, "error": f"库存不足，仅剩 {inv_qty} 件"}
    unit = price
    total = unit * quantity
    ensure_wallet(conn, user_id)
    bal = get_wallet_balance(conn, user_id)
    img_url = img or product_main_image(conn, product_id) or ""
    addrs = list_addresses(conn, user_id)
    return {
        "ok": True,
        "data": {
            "product_id": product_id,
            "product_name": name,
            "image_url": img_url,
            "unit_price": unit,
            "quantity": quantity,
            "total_amount": total,
            "wallet_balance": bal,
            "addresses": addrs,
            "can_pay": bal >= total,
        },
    }


def build_return_preview(conn: sqlite3.Connection, user_id: int, order_id: int) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT o.quantity, o.status, p.name, COALESCE(o.total_amount, o.quantity * p.price) AS amt
        FROM orders o
        JOIN products p ON p.product_id = o.product_id
        WHERE o.order_id = ? AND o.user_id = ?
        """,
        (order_id, user_id),
    ).fetchone()
    if not row:
        return {"ok": False, "error": "订单不存在或无权访问"}
    qty, status, pname, amt = int(row[0]), row[1], row[2], float(row[3])
    if status == "returned":
        return {"ok": False, "error": "该订单已退货"}
    if status not in ("paid", "pending"):
        return {"ok": False, "error": f"当前状态不可退货：{status}"}
    return {
        "ok": True,
        "data": {
            "order_id": order_id,
            "product_name": pname,
            "quantity": qty,
            "refund_amount": amt,
        },
    }


NotifyFn = Optional[Callable[[dict[str, Any]], None]]
