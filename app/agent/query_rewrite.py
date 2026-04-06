"""
RAG 检索用 Query 改写：省略主语、指代、模糊意图 → 独立可检索短句；失败时回退为拼接查询。
"""

from __future__ import annotations

import os
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from app import settings
from app.llm import get_chat_model_for_role


def _message_content(m: BaseMessage) -> str:
    c = getattr(m, "content", "")
    return c if isinstance(c, str) else str(c)


def _history_transcript(history: list[BaseMessage], max_turns: int = 8) -> str:
    lines: list[str] = []
    for m in history[-max_turns:]:
        t = getattr(m, "type", None)
        role = "用户" if t == "human" or isinstance(m, HumanMessage) else "助手"
        c = _message_content(m).strip()
        if c:
            lines.append(f"{role}：{c[:800]}")
    return "\n".join(lines)


def rewrite_rag_query_for_retrieval(
    user_text: str,
    history_messages: list[BaseMessage],
    fallback_merged: str,
) -> str:
    """
    将当前用户句与对话历史结合，改写成适合向量检索的单句查询。
    失败或输出异常时返回 fallback_merged。
    """
    ut = (user_text or "").strip()
    if not ut:
        return fallback_merged

    has_gemini = bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"))
    has_tongyi = bool(settings.DASHSCOPE_API_KEY)
    if not has_gemini and not has_tongyi:
        return fallback_merged

    if has_tongyi:
        os.environ.setdefault("DASHSCOPE_API_KEY", settings.DASHSCOPE_API_KEY)

    transcript = _history_transcript(history_messages)
    prompt = (
        "你是服装电商知识库检索助手。请将【当前问题】改写成一条独立、完整、适合向量检索的中文短句。\n"
        "规则：\n"
        "1. 若用户省略主语（如「那能机洗吗」），用对话中的主题补全。\n"
        "2. 将「它、这件、那个、这个」等指代替换为具体对象（若上文可推断）。\n"
        "3. 若问题模糊（怎么样、好不好、需要注意什么、行不行），结合上文转为具体检索句。\n"
        "4. 若已清晰，可轻微润色或保持原意。\n"
        "5. 只输出一行改写后的检索查询，不要解释、不要引号。\n\n"
        f"【对话摘录】\n{transcript or '（无）'}\n\n"
        f"【当前问题】\n{ut}\n"
    )

    try:
        model = get_chat_model_for_role("query_rewrite", temperature=0)
        out = model.invoke(prompt)
        text = (out.content if hasattr(out, "content") else str(out)).strip()
        text = text.split("\n")[0].strip().strip('"').strip("「」")
        if 2 <= len(text) <= 500:
            return text
    except Exception:
        pass
    return fallback_merged
