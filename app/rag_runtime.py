"""
RAG 与客服路由单例：避免每个请求重复初始化 Chroma / 嵌入模型（显著降低首包延迟）。
"""

from __future__ import annotations

from threading import Lock

from app.agent.router import CustomerRouter

_lock = Lock()
_router: CustomerRouter | None = None


def get_customer_router() -> CustomerRouter:
    global _router
    with _lock:
        if _router is None:
            _router = CustomerRouter()
        return _router


def reset_customer_router_for_tests() -> None:
    """仅测试用：释放单例。"""
    global _router
    with _lock:
        _router = None
