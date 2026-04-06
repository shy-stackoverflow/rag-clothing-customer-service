"""多模型路由（按业务角色选择 GLM / Gemini / 通义&Yi / DeepSeek）。"""

from app.llm.model_router import (
    get_chat_model_for_role,
    trace_model_label_for_role,
)

__all__ = ["get_chat_model_for_role", "trace_model_label_for_role"]
