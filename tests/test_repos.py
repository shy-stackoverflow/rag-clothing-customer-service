"""
业务库事务测试：临时 SQLite + 环境变量隔离。
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from cryptography.fernet import Fernet


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """独立数据库与加密密钥。"""
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.sqlite"))
    import app.settings as settings

    importlib.reload(settings)
    from app.db.database import get_connection, init_database
    from app.db.migrate import run_migrations

    init_database()
    run_migrations()
    conn = get_connection()
    yield conn
    conn.close()


def test_register_and_place_order(isolated_db) -> None:
    from app.db.field_crypto import FieldCrypto
    from app.db import repos
    from app.db import repos_extended as rex

    conn = isolated_db
    crypto = FieldCrypto()
    uid = repos.create_user(
        conn,
        crypto,
        username="tester",
        password="secret123",
        phone="13800000000",
        address="测试地址",
    )
    assert uid > 0
    repos.seed_demo_data(conn)
    rex.wallet_recharge(conn, uid, 100_000.0)
    ok, msg = repos.place_order_tx(conn, user_id=uid, product_id=1, quantity=1)
    assert ok, msg
    assert "订单号" in msg


def test_return_order(isolated_db) -> None:
    from app.db.field_crypto import FieldCrypto
    from app.db import repos
    from app.db import repos_extended as rex

    conn = isolated_db
    crypto = FieldCrypto()
    uid = repos.create_user(conn, crypto, username="u2", password="p2")
    repos.seed_demo_data(conn)
    rex.wallet_recharge(conn, uid, 100_000.0)
    ok, _ = repos.place_order_tx(conn, user_id=uid, product_id=1, quantity=1)
    assert ok
    oid = conn.execute("SELECT MAX(order_id) FROM orders").fetchone()[0]
    ok2, msg2 = repos.return_order_tx(conn, user_id=uid, order_id=int(oid))
    assert ok2, msg2


def test_stock_insufficient(isolated_db) -> None:
    from app.db.field_crypto import FieldCrypto
    from app.db import repos
    from app.db import repos_extended as rex

    conn = isolated_db
    crypto = FieldCrypto()
    uid = repos.create_user(conn, crypto, username="u3", password="p3")
    repos.seed_demo_data(conn)
    rex.wallet_recharge(conn, uid, 100_000.0)
    ok, msg = repos.place_order_tx(conn, user_id=uid, product_id=1, quantity=99999)
    assert not ok
    assert "库存" in msg
