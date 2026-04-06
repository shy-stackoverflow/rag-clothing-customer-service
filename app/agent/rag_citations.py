"""
从 LangChain Document 列表提取引用来源展示文案（向量库 metadata 须含 source）。
"""

from __future__ import annotations

from typing import Any

from langchain_core.documents import Document


def build_citation_footer(docs: list[Document], max_sources: int = 2) -> str:
    """生成【引用来源】段落；无有效来源则返回空串。"""
    if not docs:
        return ""
    seen: set[str] = set()
    parts: list[str] = []
    for d in docs:
        if len(parts) >= max_sources:
            break
        meta: dict[str, Any] = d.metadata or {}
        name = (meta.get("source") or meta.get("title") or "").strip()
        if not name:
            continue
        if name in seen:
            continue
        seen.add(name)
        extra = (meta.get("chapter") or meta.get("section") or "").strip()
        if extra:
            parts.append(f"《{name}》{extra}")
        else:
            parts.append(f"《{name}》")
    if not parts:
        return ""
    return "\n\n【引用来源】" + "；".join(parts)
