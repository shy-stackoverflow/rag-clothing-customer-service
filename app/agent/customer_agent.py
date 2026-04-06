"""
订单场景 LangChain Agent：绑定业务工具与对话记忆（checkpointer）。
"""

from __future__ import annotations

import os

from langchain.agents import create_agent
from langgraph.checkpoint.memory import MemorySaver

from app import settings
from app.llm import get_chat_model_for_role
from app.tools.business_tools import build_business_tools


def _ensure_key() -> None:
    if os.getenv("DEEPSEEK_API_KEY"):
        return
    k = settings.DASHSCOPE_API_KEY
    if not k:
        raise ValueError("请配置 DASHSCOPE_API_KEY 或 DEEPSEEK_API_KEY")
    os.environ["DASHSCOPE_API_KEY"] = k


def build_order_agent(user_id: int):
    """
    构建带工具调用的 Agent（LangGraph StateGraph）。
    使用 MemorySaver 实现多轮对话上下文（按 thread_id 区分会话）。
    """
    _ensure_key()
    tools = build_business_tools(user_id)
    model = get_chat_model_for_role("business", temperature=0.2)
    checkpointer = MemorySaver()
    system_prompt = (
        "你是服装电商的智能订单助手，只能通过提供的工具完成：搜索商品、下单、退货、推荐、查询订单状态。\n"
        "规则：\n"
        "1. 与顾客沟通时只说商品名称、品类、价格、件数，不要说「product_id」「商品编号」「商品ID」等内部术语。\n"
        "2. 顾客要下单时，先用 search_products 根据对方说的商品名或款式找到对应商品；若多条结果，用自然语言请对方选一件；"
        "若只有一条或已确认，再确认数量后调用 place_order；place_order 的 product_id 必须来自 search_products 返回的 id。\n"
        "3. 数量未说明时先问「要几件」。\n"
        "4. 退货、查单需要订单号；顾客不记得时可引导去「个人中心 → 订单」查看，或根据订单列表描述帮助核对。\n"
        "5. 推荐调用 recommend_by_history，无需参数。\n"
        "6. 信息不足时先礼貌追问，不要编造订单或商品信息。\n"
        "7. 若用户消息开头带有【近期对话摘录】，其中含你上一轮的回复；"
        "用户续说「充值好了」「继续买」等时，应结合摘录继续完成之前的购买或搜索，不要当作全新无关对话。\n"
        "8. 使用简洁中文回复。"
    )
    return create_agent(
        model,
        tools,
        system_prompt=system_prompt,
        checkpointer=checkpointer,
    )


def run_order_agent(
    agent,
    user_message: str,
    *,
    thread_id: str,
    conversation_context: str = "",
) -> str:
    """执行一轮对话，返回助手最终文本。可将近期对话摘录并入用户消息，便于续接购买等场景。"""
    from langchain_core.messages import AIMessage, HumanMessage

    content = user_message
    ctx = (conversation_context or "").strip()
    if ctx:
        cap = 2800
        c = ctx if len(ctx) <= cap else ctx[-cap:]
        content = (
            "【近期对话摘录（含助手上一轮回复，请结合理解）】\n"
            f"{c}\n\n---\n用户当前输入：\n{user_message}"
        )

    result = agent.invoke(
        {"messages": [HumanMessage(content=content)]},
        config={"configurable": {"thread_id": thread_id}},
    )
    messages = result.get("messages", [])
    for m in reversed(messages):
        if not isinstance(m, AIMessage):
            continue
        if getattr(m, "tool_calls", None):
            continue
        if m.content:
            if isinstance(m.content, str):
                return m.content
            return str(m.content)
    return "（未生成文本回复，请重试。）"
