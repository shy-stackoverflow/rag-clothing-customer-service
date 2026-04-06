"""
输入分类模块：调用大模型进行结构化意图识别。
主路径使用「主意图 + 订单子意图」单次结构化输出（classify_router_intent）。
"""

from __future__ import annotations

import os
from typing import Optional

from langchain_community.chat_models.tongyi import ChatTongyi
from pydantic import ValidationError

import config_data as project_config
from app.agent.intent_models import MainIntent, OrderSubIntent, RouterCombinedIntent
from app import settings
from app.llm import get_chat_model_for_role


def _ensure_dashscope_key() -> None:
    key = settings.DASHSCOPE_API_KEY
    if not key:
        raise ValueError("请配置 DASHSCOPE_API_KEY 或 API_KEY")
    os.environ["DASHSCOPE_API_KEY"] = key


def _ensure_intent_llm_key() -> None:
    """意图识别可用智谱 GLM 或通义；仅通义路径需要 DashScope。"""
    if os.getenv("ZHIPUAI_API_KEY"):
        return
    _ensure_dashscope_key()


def _is_order_purchase_continuation(user_text: str, conversation_context: str) -> bool:
    """
    短句续接：结合摘录中助手/用户刚谈过的购买、余额、充值等，判为继续下单意图。
    例：摘录中助手提示余额不足，用户说「充值完了」。
    """
    ut = (user_text or "").strip()
    ctx = (conversation_context or "").strip()
    if not ctx or len(ut) > 48:
        return False
    cont_kw = (
        "充值",
        "充好",
        "充完了",
        "好了",
        "继续买",
        "继续下单",
        "重新买",
        "就买",
        "还是买",
        "可以买了",
        "钱够了",
    )
    if not any(k in ut for k in cont_kw):
        return False
    ctx_sig = (
        "余额",
        "钱包",
        "充值",
        "确认购买",
        "合计",
        "¥",
        "购买",
        "下单",
        "件",
        "商品",
        "订单",
        "助手",
    )
    return any(s in ctx for s in ctx_sig)


def _meta_keyword_hit(user_text: str) -> bool:
    keys = (
        "你是谁",
        "你叫什么",
        "介绍自己",
        "自我介绍",
        "店铺",
        "卖什么",
        "营业时间",
        "怎么查看订单",
        "查看订单",
        "怎么修改地址",
        "修改地址",
        "收货地址",
        "网站功能",
        "怎么用",
    )
    return any(k in user_text for k in keys)


def _fallback_combined_intent(user_text: str) -> RouterCombinedIntent:
    """与原先主意图 + 子意图两套 fallback 语义对齐。"""
    t = user_text.lower()
    if any(k in user_text for k in ("订单", "买", "退", "货", "推荐", "下单")):
        cat = "order"
    elif any(k in t for k in ("python", "政治", "股票")):
        return RouterCombinedIntent(category="junk", brief_reason="fallback_keyword")
    elif _meta_keyword_hit(user_text):
        return RouterCombinedIntent(category="meta", brief_reason="fallback_keyword")
    else:
        cat = "knowledge"

    if cat != "order":
        return RouterCombinedIntent(category=cat, brief_reason="fallback_default")  # type: ignore[arg-type]

    if any(k in user_text for k in ("退", "换货")):
        sub = "return"
    elif any(k in user_text for k in ("推荐", "历史", "买过")):
        sub = "recommend"
    elif any(k in user_text for k in ("订单", "状态", "到哪")):
        sub = "order_status"
    elif any(k in user_text for k in ("买", "下单", "件")):
        sub = "purchase"
    else:
        sub = "irrelevant"
    return RouterCombinedIntent(
        category="order",
        order_sub=sub,
        brief_reason="fallback_keyword",
        order_sub_brief_reason="fallback",
    )


def classify_router_intent(
    user_text: str,
    model_name: Optional[str] = None,
    *,
    conversation_context: str = "",
) -> RouterCombinedIntent:
    """
    一次结构化调用同时得到主意图与（若为 order）订单子意图。
    非 order 时模型应将 order_sub 置为 null。
    """
    if _meta_keyword_hit(user_text):
        return RouterCombinedIntent(category="meta", brief_reason="keyword_meta")

    if _is_order_purchase_continuation(user_text, conversation_context):
        return RouterCombinedIntent(
            category="order",
            order_sub="purchase",
            brief_reason="context_continuation",
            order_sub_brief_reason="",
        )

    _ensure_intent_llm_key()
    if model_name:
        model = ChatTongyi(model=model_name, temperature=0)
    else:
        model = get_chat_model_for_role("intent", temperature=0)
    structured = model.with_structured_output(RouterCombinedIntent)
    ctx_block = (
        f"\n【此前对话摘录】\n{conversation_context.strip()}\n"
        if conversation_context and conversation_context.strip()
        else ""
    )
    prompt = (
        "你是电商客服意图分类器。根据用户当前这句话输出结构化字段（可结合此前对话摘录理解指代与续问）：\n"
        "【category】四选一：\n"
        "- knowledge：面料、尺码、洗护、颜色搭配、穿搭知识等；"
        "若用户只说「呢」「那」「还有吗」「详细点」「它/这件怎么洗」等短句且上文在聊服装知识，通常仍属 knowledge。\n"
        "- order：下单、购买、付款、退货退款、物流、订单号、查订单状态、根据我买过的东西推荐等。\n"
        "若摘录中助手刚提示余额不足、请充值、请确认购买，或用户刚说过要买某商品，"
        "用户当前只说「充值好了」「充完了」「继续买」「钱够了」等续接语，仍应判为 order。\n"
        "- meta：问机器人是谁、店铺介绍、营业时间、如何查看订单/修改地址、网站功能说明等。\n"
        "- junk：政治、编程、闲聊与服装购物完全无关的内容。\n"
        "【order_sub】仅当 category 为 order 时必填，从以下选一："
        "purchase（购买/下单/件数）、return（退货退款）、recommend（历史推荐/猜我喜欢）、"
        "order_status（查订单状态/物流）、irrelevant（与订单操作无关的闲聊）。"
        "续接购买、充值完成后仍要下单的短句通常仍为 purchase。"
        "若 category 不是 order，则 order_sub 必须为 null，order_sub_brief_reason 留空。\n"
        f"{ctx_block}"
        f"用户当前说：{user_text}"
    )
    try:
        out = structured.invoke(prompt)
        if out.category != "order":
            return RouterCombinedIntent(
                category=out.category,
                order_sub=None,
                brief_reason=out.brief_reason,
                order_sub_brief_reason="",
            )
        if out.order_sub is None:
            return _fallback_sub_only(user_text, out.brief_reason)
        return out
    except (ValidationError, Exception):
        if _is_order_purchase_continuation(user_text, conversation_context):
            return RouterCombinedIntent(
                category="order",
                order_sub="purchase",
                brief_reason="context_continuation_fallback",
                order_sub_brief_reason="",
            )
        return _fallback_combined_intent(user_text)


def resolve_order_sub_for_router(user_text: str, combined: RouterCombinedIntent) -> str:
    """order 路径上确保有子类；模型未填时用与 _fallback_sub_only 相同规则。"""
    if combined.order_sub is not None:
        return combined.order_sub
    return _fallback_sub_only(user_text, combined.brief_reason).order_sub  # type: ignore[return-value]


def _fallback_sub_only(user_text: str, main_reason: str) -> RouterCombinedIntent:
    """模型判为 order 但未给出子类时的本地补全。"""
    if any(k in user_text for k in ("退", "换货")):
        sub = "return"
    elif any(k in user_text for k in ("推荐", "历史", "买过")):
        sub = "recommend"
    elif any(k in user_text for k in ("订单", "状态", "到哪")):
        sub = "order_status"
    elif any(k in user_text for k in ("买", "下单", "件")):
        sub = "purchase"
    else:
        sub = "irrelevant"
    return RouterCombinedIntent(
        category="order",
        order_sub=sub,
        brief_reason=main_reason,
        order_sub_brief_reason="fallback_sub",
    )


def classify_main_intent(
    user_text: str,
    model_name: Optional[str] = None,
    *,
    conversation_context: str = "",
) -> MainIntent:
    """
    第一层分类：knowledge / order / junk / meta。
    内部走 classify_router_intent（一次合并调用）；单独调用本函数只产生一次 LLM 请求。
    """
    c = classify_router_intent(
        user_text, model_name=model_name, conversation_context=conversation_context
    )
    return MainIntent(category=c.category, brief_reason=c.brief_reason)


def classify_order_sub_intent(user_text: str, model_name: Optional[str] = None) -> OrderSubIntent:
    """
    仅订单子类细分（独立一次 LLM）。
    路由主路径请用 classify_router_intent，勿与本函数连用，以免重复请求。
    """
    _ensure_intent_llm_key()
    if model_name:
        model = ChatTongyi(model=model_name, temperature=0)
    else:
        model = get_chat_model_for_role("intent", temperature=0)
    structured = model.with_structured_output(OrderSubIntent)
    prompt = (
        "你是订单场景分类器。将用户问题分到以下之一：\n"
        "- purchase：想要购买、下单、加购物车数量等。\n"
        "- return：退货、退款、不要了。\n"
        "- recommend：根据历史购买、猜我喜欢、个性化推荐。\n"
        "- order_status：查询订单状态、订单到哪了、订单号xxx的进度。\n"
        "- irrelevant：与订单操作无关的闲聊。\n"
        f"用户说：{user_text}"
    )
    try:
        return structured.invoke(prompt)
    except (ValidationError, Exception):
        if any(k in user_text for k in ("退", "换货")):
            return OrderSubIntent(sub="return", brief_reason="fallback")
        if any(k in user_text for k in ("推荐", "历史", "买过")):
            return OrderSubIntent(sub="recommend", brief_reason="fallback")
        if any(k in user_text for k in ("订单", "状态", "到哪")):
            return OrderSubIntent(sub="order_status", brief_reason="fallback")
        if any(k in user_text for k in ("买", "下单", "件")):
            return OrderSubIntent(sub="purchase", brief_reason="fallback")
        return OrderSubIntent(sub="irrelevant", brief_reason="fallback")
