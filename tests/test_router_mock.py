"""
路由层单元测试：Mock 大模型分类，避免真实 API 调用。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet


@pytest.fixture()
def router_env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "r.db"))
    import importlib

    import app.settings as settings

    importlib.reload(settings)
    from app.db.database import init_database
    from app.db.migrate import run_migrations

    init_database()
    run_migrations()
    from app.bootstrap import ensure_cwd

    ensure_cwd()


@pytest.fixture()
def mock_rag_chain():
    """避免初始化 RagService 时连接向量库与嵌入模型。"""
    with patch("app.agent.router.RagService") as MR:
        chain = MagicMock()
        chain.invoke.return_value = "mock_rag_answer"
        inst = MR.return_value
        inst.get_conversation_chain.return_value = chain
        inst.invoke_knowledge_answer.return_value = "mock_rag_answer"
        yield MR


def test_junk_path_returns_polite(router_env, mock_rag_chain) -> None:
    from app.agent.router import CustomerRouter
    from app.agent.intent_models import RouterCombinedIntent

    with patch("app.agent.router.classify_router_intent") as m:
        m.return_value = RouterCombinedIntent(category="junk", brief_reason="t")
        r = CustomerRouter().chat(1, "s1", "写一段 Python 爬虫")
        assert "抱歉" in r.answer or "无法" in r.answer
        assert r.main_category == "junk"


def test_recommend_path(router_env, mock_rag_chain) -> None:
    from app.agent.router import CustomerRouter
    from app.agent.intent_models import RouterCombinedIntent
    from app.db.database import get_connection
    from app.db.field_crypto import FieldCrypto
    from app.db import repos

    conn = get_connection()
    crypto = FieldCrypto()
    uid = repos.create_user(conn, crypto, username="rec", password="x")
    repos.seed_demo_data(conn)
    conn.close()

    with patch("app.agent.router.classify_router_intent") as m1:
        m1.return_value = RouterCombinedIntent(
            category="order",
            order_sub="recommend",
            brief_reason="t",
        )
        res = CustomerRouter().chat(uid, "s2", "给我推荐")
        assert res.order_sub == "recommend"
        assert len(res.answer) > 0
