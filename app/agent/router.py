"""
客服路由：先分类，再调用 RAG 或订单 Agent / 直连工具。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import config_data as project_config

from app.agent.classifier import classify_router_intent, resolve_order_sub_for_router
from app.agent.customer_agent import build_order_agent, run_order_agent
from app.agent.intent_models import RouterCombinedIntent, ToolParams
from app.llm import trace_model_label_for_role
from app.observability.request_trace import (
    RequestTrace,
    format_trace_footer_for_display,
    new_trace_id,
    strip_trace_footer_for_history,
)
from app.db.database import get_connection
from app.db import repos
from app.db import repos_extended
from rag import RagService


POLITE_JUNK = "抱歉，我主要负责服装相关咨询与订单服务，暂时无法回答该问题。您可以问我面料、尺码、洗护、搭配，或下单与售后问题。"
POLITE_ORDER_IRRELEVANT = (
    "抱歉，我没有理解您的订单需求。您可以说「我要买那件白T恤两件」「牛仔裤退货」「查一下订单状态」等。"
)

FOLLOW_HINT = (
    "\n\n---\n**您还可以：**\n"
    "- [查看订单与钱包](#/profile?tab=orders)\n"
    "- [去店铺选购](#/shop)\n"
    "- [管理收货地址](#/profile?tab=addresses)\n"
    "\n欢迎继续提问面料、尺码或售后问题。"
)


def strip_follow_hint_for_history(answer: str) -> str:
    """写入会话记忆时去掉页脚链接，减轻噪声与 token 占用。"""
    marker = "\n\n---\n**您还可以：**"
    if marker in answer:
        return answer.split(marker, 1)[0].strip()
    return answer.strip()


def strip_footers_for_history(answer: str) -> str:
    """写入会话记忆前去掉「您还可以」与「耗时追踪」展示块。"""
    t = strip_trace_footer_for_history(answer)
    return strip_follow_hint_for_history(t)


def _meta_reply(user_text: str) -> str:
    """店铺/自我介绍/功能引导（Markdown 含站内链接）。"""
    t = user_text.lower()
    if any(k in user_text for k in ("你是谁", "你叫什么", "介绍", "自我介绍")):
        body = (
            "我是**衣智服装智能客服**，可以帮您：服装知识问答、推荐尺码与搭配、"
            "下单与退货、查询订单状态，并引导您使用本站的店铺与个人中心。"
        )
    elif any(k in user_text for k in ("店铺", "卖什么", "营业")):
        body = (
            "我们是一家**线上服装店铺**，主营休闲、牛仔、运动等品类。"
            "您可以在「店铺」页浏览全部商品、库存与价格。"
        )
    elif any(k in user_text for k in ("订单", "查看订单")):
        body = "在 **个人中心 → 订单** 可查看历史订单、状态与金额。"
    elif any(k in user_text for k in ("地址", "收货")):
        body = "在 **个人中心 → 地址** 可新增、修改默认收货地址。"
    elif "功能" in user_text or "怎么用" in t:
        body = "本站提供：**智能问答**、**店铺选购**、**钱包支付**与**订单售后**，登录后均可使用。"
    else:
        body = "我是服装电商智能助手，可为您解答穿搭与订单问题，并引导您使用个人中心与店铺页面。"
    return body + FOLLOW_HINT


@dataclass
class RouterResult:
    """单次对话输出与可观测指标。"""

    answer: str
    main_category: str
    order_sub: Optional[str] = None
    elapsed_ms: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)
    modal: Optional[dict[str, Any]] = None
    suggested_replies: list[str] = field(default_factory=list)
    trace: Optional[dict[str, Any]] = None


def _finalize_router_result(
    res: RouterResult,
    trace: Optional[RequestTrace],
    *,
    t_fmt_start: Optional[float] = None,
) -> RouterResult:
    if trace is None:
        return res
    if t_fmt_start is not None:
        trace.record("output_formatting", (time.perf_counter() - t_fmt_start) * 1000)
    td = trace.to_dict()
    res.trace = td
    res.answer = res.answer + format_trace_footer_for_display(td)
    return res


def _extract_params(user_text: str, *, conversation_context: str = "") -> ToolParams:
    """从句子中抽取订单号、商品号、数量（用于查单等场景）。"""
    import os
    from pydantic import ValidationError

    from app import settings
    from app.llm import get_chat_model_for_role

    if not settings.DASHSCOPE_API_KEY and not os.getenv("ZHIPUAI_API_KEY"):
        return ToolParams()
    if settings.DASHSCOPE_API_KEY:
        os.environ.setdefault("DASHSCOPE_API_KEY", settings.DASHSCOPE_API_KEY)
    model = get_chat_model_for_role("intent", temperature=0)
    structured = model.with_structured_output(ToolParams)
    ctx_block = (
        f"\n【此前对话摘录（含助手回复）】\n{conversation_context.strip()}\n"
        if conversation_context and conversation_context.strip()
        else ""
    )
    prompt = (
        "从用户话中提取（务必结合摘录：若用户只说「充值好了」「继续买」等续接语，"
        "商品与件数应从摘录中用户或助手谈过的购买意向推断）：\n"
        "- product_id：仅当用户明确说出数字形式的「商品编号」时填写，否则留空；不要猜测。\n"
        "- quantity：购买件数，整数；用户有购买意向但未说明件数时填 1；摘录中已说过件数则沿用。\n"
        "- order_id：订单号，整数。\n"
        "- product_name_hint：用户想买的商品的名称、款式或品类关键词（如 白T恤、牛仔外套），没有则留空；"
        "续接购买时可仅从摘录中用户原话提取。\n"
        f"{ctx_block}"
        f"用户当前说：{user_text}"
    )
    try:
        return structured.invoke(prompt)
    except (ValidationError, Exception):
        return ToolParams()


def _extract_params_traced(
    user_text: str,
    trace: Optional[RequestTrace],
    *,
    conversation_context: str = "",
) -> ToolParams:
    t0 = time.perf_counter()
    p = _extract_params(user_text, conversation_context=conversation_context)
    if trace is not None:
        trace.record(
            "llm_generation",
            (time.perf_counter() - t0) * 1000,
            model=trace_model_label_for_role("intent"),
            phase="parameter_extraction",
        )
    return p


class CustomerRouter:
    """
    多轮对话入口：内部按会话维护 RagService 链与订单 Agent 实例（按 user_id + session）。
    """

    def __init__(self) -> None:
        self._rag = RagService()
        self._conversation_chain = self._rag.get_conversation_chain()
        self._order_agents: dict[str, Any] = {}

    def _order_agent_key(self, user_id: int, session_id: str) -> str:
        return f"{user_id}:{session_id}"

    def _get_order_agent(self, user_id: int, session_id: str):
        key = self._order_agent_key(user_id, session_id)
        if key not in self._order_agents:
            self._order_agents[key] = build_order_agent(user_id)
        return self._order_agents[key]

    def chat(
        self,
        user_id: int,
        session_id: str,
        user_text: str,
        *,
        conversation_context: str = "",
        trace: Optional[RequestTrace] = None,
        prefetched_combined: Optional[RouterCombinedIntent] = None,
    ) -> RouterResult:
        """处理用户输入并返回回答与分类信息。"""
        t0 = time.perf_counter()
        t_entry = t0
        detail: dict[str, Any] = {}
        if trace is None:
            trace = RequestTrace(new_trace_id(), user_id, session_id, user_text)

        if prefetched_combined is not None:
            combined = prefetched_combined
        else:
            t_before_intent = time.perf_counter()
            if not trace.has_step("request_received"):
                trace.record("request_received", (t_before_intent - t_entry) * 1000)
            t_ic = time.perf_counter()
            combined = classify_router_intent(
                user_text, conversation_context=conversation_context
            )
            trace.record(
                "intent_classification",
                (time.perf_counter() - t_ic) * 1000,
                result=combined.category,
                order_sub=combined.order_sub,
                model=trace_model_label_for_role("intent"),
            )

        detail["main_intent"] = {
            "category": combined.category,
            "brief_reason": combined.brief_reason,
        }
        main_cat = combined.category

        if main_cat == "knowledge":
            try:
                ans = self._rag.invoke_knowledge_answer(
                    user_text,
                    session_id,
                    t_pipeline_start=t0,
                    trace=trace,
                    include_trace_footer=False,
                )
            except Exception as e:
                ans = f"知识库回答暂时不可用：{e}"
                trace.status = "error"
            elapsed = (time.perf_counter() - t0) * 1000
            t_h = time.perf_counter()
            full = ans + FOLLOW_HINT
            trace.record(
                "output_formatting",
                (time.perf_counter() - t_h) * 1000,
                phase="append_follow_hint",
            )
            td = trace.to_dict()
            return RouterResult(
                answer=full + format_trace_footer_for_display(td),
                main_category="knowledge",
                elapsed_ms=elapsed,
                detail=detail,
                suggested_replies=["查看订单", "去店铺逛逛", "面料怎么选"],
                trace=td,
            )

        if main_cat == "meta":
            elapsed = (time.perf_counter() - t0) * 1000
            t_fmt = time.perf_counter()
            return _finalize_router_result(
                RouterResult(
                    answer=_meta_reply(user_text),
                    main_category="meta",
                    elapsed_ms=elapsed,
                    detail=detail,
                    suggested_replies=["店铺有什么", "怎么查订单", "怎么改地址"],
                ),
                trace,
                t_fmt_start=t_fmt,
            )

        if main_cat == "junk":
            elapsed = (time.perf_counter() - t0) * 1000
            t_fmt = time.perf_counter()
            return _finalize_router_result(
                RouterResult(
                    answer=POLITE_JUNK,
                    main_category="junk",
                    elapsed_ms=elapsed,
                    detail=detail,
                ),
                trace,
                t_fmt_start=t_fmt,
            )

        # 订单相关（主意图 + 子意图已在 classify_router_intent 一次完成）
        sub_name = resolve_order_sub_for_router(user_text, combined)
        detail["order_sub_intent"] = {
            "sub": sub_name,
            "brief_reason": combined.order_sub_brief_reason
            if combined.order_sub is not None
            else "fallback_sub",
        }

        if sub_name == "irrelevant":
            elapsed = (time.perf_counter() - t0) * 1000
            t_fmt = time.perf_counter()
            return _finalize_router_result(
                RouterResult(
                    answer=POLITE_ORDER_IRRELEVANT,
                    main_category="order",
                    order_sub=sub_name,
                    elapsed_ms=elapsed,
                    detail=detail,
                ),
                trace,
                t_fmt_start=t_fmt,
            )

        if sub_name == "recommend":
            t_tc = time.perf_counter()
            conn = get_connection()
            try:
                items = repos.recommend_products_for_user(conn, user_id, limit=5)
            finally:
                conn.close()
            trace.record(
                "tool_call",
                (time.perf_counter() - t_tc) * 1000,
                name="recommend_products_for_user",
            )
            if not items:
                ans = "暂无推荐结果，您可多购买几件心仪商品，推荐会更准。"
            else:
                lines = [
                    f"- **{x['name']}**（{x['category']}，¥{x['price']}）"
                    for x in items
                ]
                ans = "根据您的购买记录，为您推荐：\n" + "\n".join(lines)
            elapsed = (time.perf_counter() - t0) * 1000
            t_fmt = time.perf_counter()
            return _finalize_router_result(
                RouterResult(
                    answer=ans,
                    main_category="order",
                    order_sub=sub_name,
                    elapsed_ms=elapsed,
                    detail=detail,
                ),
                trace,
                t_fmt_start=t_fmt,
            )

        if sub_name == "order_status":
            params = _extract_params_traced(
                user_text, trace, conversation_context=conversation_context
            )
            detail["extracted_params"] = params.model_dump()
            if params.order_id is None:
                elapsed = (time.perf_counter() - t0) * 1000
                t_fmt = time.perf_counter()
                return _finalize_router_result(
                    RouterResult(
                        answer="请告诉我**订单号**；若不清楚，可在 **个人中心 → 订单** 中查看。",
                        main_category="order",
                        order_sub=sub_name,
                        elapsed_ms=elapsed,
                        detail=detail,
                    ),
                    trace,
                    t_fmt_start=t_fmt,
                )
            t_tc = time.perf_counter()
            conn = get_connection()
            try:
                st = repos.get_order_status(conn, user_id=user_id, order_id=params.order_id)
            finally:
                conn.close()
            trace.record(
                "tool_call",
                (time.perf_counter() - t_tc) * 1000,
                name="get_order_status",
            )
            if st is None:
                ans = "订单不存在。"
            elif st.startswith("无权"):
                ans = st
            else:
                ans = f"订单 {params.order_id} 当前状态：{st}"
            elapsed = (time.perf_counter() - t0) * 1000
            t_fmt = time.perf_counter()
            return _finalize_router_result(
                RouterResult(
                    answer=ans,
                    main_category="order",
                    order_sub=sub_name,
                    elapsed_ms=elapsed,
                    detail=detail,
                ),
                trace,
                t_fmt_start=t_fmt,
            )

        if sub_name == "purchase":
            params = _extract_params_traced(
                user_text, trace, conversation_context=conversation_context
            )
            detail["extracted_params"] = params.model_dump()
            pid = params.product_id
            qty = params.quantity
            # 未返回件数时默认 1，否则无法满足「pid 且 qty」的预览弹窗条件
            if qty is None and (
                pid is not None
                or (
                    params.product_name_hint
                    and str(params.product_name_hint).strip()
                )
            ):
                qty = 1
            if pid is None and qty and params.product_name_hint:
                t_tc = time.perf_counter()
                conn = get_connection()
                try:
                    items = repos.search_products(conn, keyword=params.product_name_hint, limit=8)
                finally:
                    conn.close()
                trace.record(
                    "tool_call",
                    (time.perf_counter() - t_tc) * 1000,
                    name="search_products",
                )
                if len(items) == 1:
                    pid = int(items[0]["product_id"])
                elif len(items) > 1:
                    elapsed = (time.perf_counter() - t0) * 1000
                    lines = [
                        f"- **{x['name']}**（¥{float(x['price']):.2f}，{x['category']}）"
                        for x in items[:5]
                    ]
                    t_fmt = time.perf_counter()
                    return _finalize_router_result(
                        RouterResult(
                            answer=(
                                "找到多款可能符合您描述的商品，请直接说**要买哪一件**（可以说全名）：\n"
                                + "\n".join(lines)
                            )
                            + FOLLOW_HINT,
                            main_category="order",
                            order_sub=sub_name,
                            elapsed_ms=elapsed,
                            detail=detail,
                            suggested_replies=["我要第一件", "去店铺逛逛"],
                        ),
                        trace,
                        t_fmt_start=t_fmt,
                    )
            if pid and qty:
                t_tc = time.perf_counter()
                conn = get_connection()
                try:
                    preview = repos_extended.build_purchase_preview(
                        conn, user_id, pid, qty
                    )
                finally:
                    conn.close()
                trace.record(
                    "tool_call",
                    (time.perf_counter() - t_tc) * 1000,
                    name="build_purchase_preview",
                )
                elapsed = (time.perf_counter() - t0) * 1000
                if not preview.get("ok"):
                    t_fmt = time.perf_counter()
                    return _finalize_router_result(
                        RouterResult(
                            answer=f"无法预览订单：{preview.get('error', '未知错误')}",
                            main_category="order",
                            order_sub=sub_name,
                            elapsed_ms=elapsed,
                            detail=detail,
                        ),
                        trace,
                        t_fmt_start=t_fmt,
                    )
                data = preview["data"]
                if not data.get("can_pay"):
                    t_fmt = time.perf_counter()
                    return _finalize_router_result(
                        RouterResult(
                            answer=(
                                f"订单金额 **¥{data['total_amount']:.2f}**，当前钱包 **¥{data['wallet_balance']:.2f}**，余额不足。\n"
                                f"[前往充值](#/profile?tab=wallet)"
                            ),
                            main_category="order",
                            order_sub=sub_name,
                            elapsed_ms=elapsed,
                            detail=detail,
                        ),
                        trace,
                        t_fmt_start=t_fmt,
                    )
                ans = (
                    f"**请确认购买**\n\n"
                    f"- {data['product_name']} × {data['quantity']}\n"
                    f"- 单价 ¥{data['unit_price']:.2f}，合计 **¥{data['total_amount']:.2f}**\n\n"
                    f"请在弹窗中确认，确认后将从钱包扣款。"
                )
                t_fmt = time.perf_counter()
                return _finalize_router_result(
                    RouterResult(
                        answer=ans + FOLLOW_HINT,
                        main_category="order",
                        order_sub=sub_name,
                        elapsed_ms=elapsed,
                        detail=detail,
                        modal={"kind": "purchase", **data},
                    ),
                    trace,
                    t_fmt_start=t_fmt,
                )

        if sub_name == "return":
            params = _extract_params_traced(
                user_text, trace, conversation_context=conversation_context
            )
            detail["extracted_params"] = params.model_dump()
            if params.order_id:
                t_tc = time.perf_counter()
                conn = get_connection()
                try:
                    preview = repos_extended.build_return_preview(
                        conn, user_id, params.order_id
                    )
                finally:
                    conn.close()
                trace.record(
                    "tool_call",
                    (time.perf_counter() - t_tc) * 1000,
                    name="build_return_preview",
                )
                elapsed = (time.perf_counter() - t0) * 1000
                if not preview.get("ok"):
                    t_fmt = time.perf_counter()
                    return _finalize_router_result(
                        RouterResult(
                            answer=f"无法预览退货：{preview.get('error', '未知错误')}",
                            main_category="order",
                            order_sub=sub_name,
                            elapsed_ms=elapsed,
                            detail=detail,
                        ),
                        trace,
                        t_fmt_start=t_fmt,
                    )
                data = preview["data"]
                ans = (
                    f"**请确认退货**\n\n"
                    f"- 订单号 {data['order_id']}\n"
                    f"- {data['product_name']} × {data['quantity']}\n"
                    f"- 预计退款 **¥{data['refund_amount']:.2f}**（退回钱包）"
                )
                t_fmt = time.perf_counter()
                return _finalize_router_result(
                    RouterResult(
                        answer=ans + FOLLOW_HINT,
                        main_category="order",
                        order_sub=sub_name,
                        elapsed_ms=elapsed,
                        detail=detail,
                        modal={"kind": "return", **data},
                    ),
                    trace,
                    t_fmt_start=t_fmt,
                )

        # purchase / return：参数不全时走 Agent 多轮工具调用
        agent = self._get_order_agent(user_id, session_id)
        thread_id = f"u{user_id}_s{session_id}"
        t_llm = time.perf_counter()
        try:
            ans = run_order_agent(
                agent,
                user_text,
                thread_id=thread_id,
                conversation_context=conversation_context,
            )
        except Exception as e:
            ans = f"订单助手处理异常：{e}"
            trace.status = "error"
        trace.record(
            "llm_generation",
            (time.perf_counter() - t_llm) * 1000,
            model=trace_model_label_for_role("business"),
            phase="order_agent",
        )
        elapsed = (time.perf_counter() - t0) * 1000
        t_fmt = time.perf_counter()
        return _finalize_router_result(
            RouterResult(
                answer=ans + FOLLOW_HINT,
                main_category="order",
                order_sub=sub_name,
                elapsed_ms=elapsed,
                detail=detail,
                suggested_replies=["查订单状态", "给我推荐"],
            ),
            trace,
            t_fmt_start=t_fmt,
        )


def format_router_result_for_display(res: RouterResult) -> str:
    """供 UI 展示时附带调试摘要（可选）。"""
    meta = f"[分类: {res.main_category}"
    if res.order_sub:
        meta += f" / {res.order_sub}"
    meta += f" | {res.elapsed_ms:.0f}ms]"
    return f"{res.answer}\n\n---\n{meta}"
