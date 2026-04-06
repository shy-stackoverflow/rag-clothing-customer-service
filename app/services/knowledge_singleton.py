"""KnowledgeBaseService 懒加载单例（管理端上传知识库时复用 Chroma 连接）。"""

from __future__ import annotations

from threading import Lock

_lock = Lock()
_svc = None


def get_knowledge_base_service():
    global _svc
    with _lock:
        if _svc is None:
            from knowledge_base import KnowledgeBaseService

            _svc = KnowledgeBaseService()
        return _svc
