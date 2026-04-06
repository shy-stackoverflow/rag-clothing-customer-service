"""
意图分类的结构化输出模型（供 ChatTongyi 等模型绑定 structured output 使用）。
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RouterCombinedIntent(BaseModel):
    """
    一次调用同时输出主意图与订单子意图（非 order 时 order_sub 为 null）。
    """

    category: Literal["knowledge", "order", "junk", "meta"] = Field(
        description=(
            "knowledge=服装知识问答；order=下单退货推荐查单；"
            "meta=自我介绍/店铺/功能引导；junk=与服装购物无关"
        )
    )
    order_sub: Optional[
        Literal["purchase", "return", "recommend", "order_status", "irrelevant"]
    ] = Field(
        default=None,
        description="仅当 category=order 时必填；否则必须为 null",
    )
    brief_reason: str = Field(default="", description="主类理由")
    order_sub_brief_reason: str = Field(default="", description="子类理由，非 order 时留空")


class MainIntent(BaseModel):
    """第一层：用户输入大类。"""

    category: Literal["knowledge", "order", "junk", "meta"] = Field(
        description=(
            "knowledge=服装面料尺码洗护搭配等知识；order=下单退货推荐查单；"
            "meta=自我介绍、店铺介绍、如何使用本站功能（含查看订单、修改地址等）；"
            "junk=与服装购物完全无关的政治编程等"
        )
    )
    brief_reason: str = Field(default="", description="分类理由（内部调试用）")


class OrderSubIntent(BaseModel):
    """第二层：订单相关问题子类。"""

    sub: Literal["purchase", "return", "recommend", "order_status", "irrelevant"] = Field(
        description="purchase=下单购买；return=退货；recommend=基于历史的推荐；order_status=查订单状态；irrelevant=无法归类的订单闲聊"
    )
    brief_reason: str = Field(default="", description="子类理由")


class ToolParams(BaseModel):
    """从自然语言中抽取的工具参数（可选辅助）。"""

    product_id: int | None = None
    quantity: int | None = None
    order_id: int | None = None
    product_name_hint: str | None = Field(
        default=None,
        description="用户想买的商品名称、款式或品类关键词（如 白T恤、牛仔外套），无则留空",
    )
