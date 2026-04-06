"""
按业务角色选择不同厂商模型（多 Agent 协作）。

默认映射（可通过环境变量覆盖）：
- intent：GLM-4-Flash（智谱，最快结构化意图）
- query_rewrite：Gemini 1.5 Flash（长上下文改写）
- rag：通义千问（或 Yi 类 OpenAI 兼容端点）
- business：DeepSeek Chat（业务/工具 Agent）

未配置某厂商 API Key 时自动回退到 DashScope 通义，避免启动失败。
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_community.chat_models.tongyi import ChatTongyi

import config_data as project_config

LLMRole = Literal["intent", "query_rewrite", "rag", "business"]


def _tongyi_light(temperature: float = 0.0) -> ChatTongyi:
    return ChatTongyi(model=project_config.chat_model_light_name, temperature=temperature)


def _tongyi_main(temperature: float = 0.2) -> ChatTongyi:
    return ChatTongyi(model=project_config.chat_model_name, temperature=temperature)


def _build_glm_intent(temperature: float) -> BaseChatModel:
    key = os.getenv("ZHIPUAI_API_KEY")
    if not key:
        return _tongyi_light(temperature)
    try:
        from langchain_community.chat_models import ChatZhipuAI

        model_id = os.getenv("GLM_INTENT_MODEL", "glm-4-flash")
        return ChatZhipuAI(
            api_key=key,
            model=model_id,
            temperature=max(0.01, min(0.99, temperature or 0.01)),
        )
    except Exception:
        return _tongyi_light(temperature)


def _build_gemini_query_rewrite(temperature: float) -> BaseChatModel:
    key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not key:
        return _tongyi_light(temperature)
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI

        model_id = os.getenv("GEMINI_QUERY_REWRITE_MODEL", "gemini-1.5-flash")
        return ChatGoogleGenerativeAI(
            model=model_id,
            api_key=key,
            temperature=temperature,
        )
    except Exception:
        return _tongyi_light(temperature)


def _build_rag_model(temperature: float) -> BaseChatModel:
    backend = (os.getenv("RAG_LLM_BACKEND") or "tongyi").strip().lower()
    if backend in ("yi", "openai", "openai_compatible"):
        base = os.getenv("YI_OPENAI_BASE") or os.getenv("OPENAI_BASE_URL")
        key = os.getenv("YI_API_KEY") or os.getenv("OPENAI_API_KEY")
        model_id = os.getenv("YI_CHAT_MODEL") or "yi-1.5-34b-chat"
        if base and key:
            try:
                from langchain_community.chat_models import ChatOpenAI

                return ChatOpenAI(
                    model=model_id,
                    openai_api_key=key,
                    openai_api_base=base.rstrip("/"),
                    temperature=temperature,
                )
            except Exception:
                pass
    return _tongyi_main(temperature)


def _build_deepseek_business(temperature: float) -> BaseChatModel:
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        return _tongyi_main(temperature)
    try:
        from langchain_community.chat_models import ChatOpenAI

        model_id = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        return ChatOpenAI(
            model=model_id,
            openai_api_key=key,
            openai_api_base="https://api.deepseek.com",
            temperature=temperature,
        )
    except Exception:
        return _tongyi_main(temperature)


@lru_cache(maxsize=16)
def get_chat_model_for_role_cached(
    role: str,
    temperature_key: str,
) -> BaseChatModel:
    """内部缓存：temperature 用离散字符串避免 float 缓存失效。"""
    t = float(temperature_key)
    if role == "intent":
        return _build_glm_intent(t)
    if role == "query_rewrite":
        return _build_gemini_query_rewrite(t)
    if role == "rag":
        return _build_rag_model(t)
    if role == "business":
        return _build_deepseek_business(t)
    return _tongyi_light(t)


def get_chat_model_for_role(
    role: LLMRole,
    *,
    temperature: float = 0.0,
) -> BaseChatModel:
    """返回对应角色的 Chat 模型实例。"""
    # 量化温度避免缓存爆炸
    tk = f"{float(temperature):.4f}"
    return get_chat_model_for_role_cached(role, tk)


def trace_model_label_for_role(role: LLMRole) -> str:
    """链路追踪里展示的模型名（近似）。"""
    if role == "intent":
        if os.getenv("ZHIPUAI_API_KEY"):
            return os.getenv("GLM_INTENT_MODEL", "glm-4-flash")
        return project_config.chat_model_light_name
    if role == "query_rewrite":
        if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
            return os.getenv("GEMINI_QUERY_REWRITE_MODEL", "gemini-1.5-flash")
        return project_config.chat_model_light_name
    if role == "rag":
        backend = (os.getenv("RAG_LLM_BACKEND") or "tongyi").lower()
        if backend in ("yi", "openai", "openai_compatible") and (
            os.getenv("YI_OPENAI_BASE") or os.getenv("OPENAI_BASE_URL")
        ) and (os.getenv("YI_API_KEY") or os.getenv("OPENAI_API_KEY")):
            return os.getenv("YI_CHAT_MODEL") or "yi-openai"
        return project_config.chat_model_name
    if role == "business":
        if os.getenv("DEEPSEEK_API_KEY"):
            return os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        return project_config.chat_model_name
    return project_config.chat_model_light_name
