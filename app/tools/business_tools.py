"""
业务工具函数：search_products、place_order、return_order、recommend_by_history、query_order_status。
rag_query 单独在路由层调用现有 RagService，也可注入为工具供 Agent 使用。
"""

from __future__ import annotations

import json
from typing import Callable, List

from langchain_core.tools import tool

from app.db.database import get_connection
from app.db import repos


def build_business_tools(user_id: int) -> list:
    """
    为指定登录用户绑定 user_id 的工具列表（闭包），供 LangChain Agent 使用。
    """

    @tool
    def search_products(keyword: str = "") -> str:
        """
        在店铺内按商品名称、品类或简介关键词查找可售商品。
        keyword 用顾客原话里的商品名即可，例如「白T恤」「牛仔裤」；留空则列出店内商品（前若干条）。
        返回 JSON 列表，每条含 id、name、category、price、有货；下单前用此结果确认是哪一件。
        """
        conn = get_connection()
        try:
            items = repos.search_products(conn, keyword=keyword or "", limit=15)
            if not items:
                return "未找到匹配商品，可换个说法，或去「店铺」页查看全部商品名后再试。"
            out = [
                {
                    "id": int(x["product_id"]),
                    "name": x["name"],
                    "category": x["category"],
                    "price": float(x["price"]),
                    "有货": (x.get("inv_qty") or 0) > 0,
                }
                for x in items
            ]
            return json.dumps(out, ensure_ascii=False)
        finally:
            conn.close()

    @tool
    def place_order(product_id: int, quantity: int) -> str:
        """
        创建订单并扣减库存。product_id 必须来自 search_products 返回结果里的 id，不要向顾客索要「编号」或「ID」。
        quantity 为购买件数；与顾客沟通时只说商品名称与数量。
        """
        conn = get_connection()
        try:
            ok, msg = repos.place_order_tx(conn, user_id=user_id, product_id=product_id, quantity=quantity)
            return msg if ok else f"错误：{msg}"
        finally:
            conn.close()

    @tool
    def return_order(order_id: int) -> str:
        """申请退货并恢复库存。参数：order_id 订单号。"""
        conn = get_connection()
        try:
            ok, msg = repos.return_order_tx(conn, user_id=user_id, order_id=order_id)
            return msg if ok else f"错误：{msg}"
        finally:
            conn.close()

    @tool
    def recommend_by_history() -> str:
        """根据当前用户历史购买记录推荐可能感兴趣的商品，无参数。"""
        conn = get_connection()
        try:
            items = repos.recommend_products_for_user(conn, user_id, limit=5)
            if not items:
                return "暂无推荐：请先购买或等待商品数据完善。"
            return json.dumps(items, ensure_ascii=False)
        finally:
            conn.close()

    @tool
    def query_order_status(order_id: int) -> str:
        """查询订单当前状态。参数：order_id 订单号。"""
        conn = get_connection()
        try:
            st = repos.get_order_status(conn, user_id=user_id, order_id=order_id)
            if st is None:
                return "订单不存在。"
            if st.startswith("无权"):
                return st
            return f"订单 {order_id} 状态：{st}"
        finally:
            conn.close()

    return [search_products, place_order, return_order, recommend_by_history, query_order_status]


def rag_query_tool_factory(rag_callable: Callable[[str], str]):
    """将 RAG 查询封装为单参数工具。"""

    @tool
    def rag_query(query: str) -> str:
        """服装知识库检索与问答。参数：query 用户问题原文。"""
        try:
            return rag_callable(query)
        except Exception as e:
            return f"RAG 查询失败：{e}"

    return rag_query
