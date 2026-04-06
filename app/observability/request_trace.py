"""
单次请求的链路追踪：trace_id、分步耗时（毫秒）、与提示词约定一致的 JSON 结构。
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterator


def new_trace_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"trace_{ts}_{uuid.uuid4().hex[:8]}"


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# 与 strip_footers_for_history 配合：去掉展示用耗时块
TRACE_FOOTER_MARKER = "\n\n---\n**耗时追踪**"

_STEP_LABELS: Dict[str, str] = {
    "request_received": "请求接收",
    "intent_classification": "意图识别",
    "order_sub_intent": "订单子意图",
    "query_rewrite": "Query 改写",
    "rag_retrieval": "RAG 检索",
    "tool_call": "工具调用",
    "llm_generation": "模型生成",
    "output_formatting": "输出格式化",
}


def format_trace_footer_for_display(trace_dict: dict[str, Any]) -> str:
    """
    将 trace JSON 格式化为用户可见的 Markdown 段落（各步骤耗时毫秒 + 总耗时）。
    """
    steps = trace_dict.get("steps") or []
    total = trace_dict.get("total_duration_ms")
    lines: list[str] = [
        TRACE_FOOTER_MARKER,
        "",
        "**各步骤耗时**（毫秒）",
    ]
    for s in steps:
        key = str(s.get("step", ""))
        label = _STEP_LABELS.get(key, key)
        ms = float(s.get("duration_ms", 0.0))
        bits: list[str] = []
        if s.get("result") is not None:
            bits.append(f"结果={s['result']}")
        if s.get("phase") is not None:
            bits.append(f"阶段={s['phase']}")
        if s.get("name") is not None:
            bits.append(f"{s['name']}")
        if s.get("model") is not None:
            bits.append(f"模型={s['model']}")
        if s.get("documents_count") is not None:
            bits.append(f"文档数={s['documents_count']}")
        extra = f"（{', '.join(bits)}）" if bits else ""
        lines.append(f"- **{label}**: {ms:.2f} ms{extra}")
    if total is not None:
        lines.append(f"- **总耗时**: {float(total):.2f} ms")
    return "\n".join(lines)


def strip_trace_footer_for_history(answer: str) -> str:
    """写入会话记忆前去掉「耗时追踪」展示块。"""
    if TRACE_FOOTER_MARKER in answer:
        return answer.split(TRACE_FOOTER_MARKER, 1)[0].strip()
    return answer.strip()


@dataclass
class _Step:
    step: str
    duration_ms: float
    timestamp: str
    fields: dict[str, Any] = field(default_factory=dict)


class RequestTrace:
    """
    收集各步骤耗时；to_dict() 输出与「智能服装客服链路追踪」提示词一致的扁平结构。
    """

    def __init__(
        self,
        trace_id: str,
        user_id: str | int,
        session_id: str,
        user_input: str,
    ) -> None:
        self.trace_id = trace_id
        self.user_id = str(user_id)
        self.session_id = session_id
        self.user_input = user_input
        self.timestamp = _iso_now()
        self._t0 = time.perf_counter()
        self._steps: list[_Step] = []
        self.status: str = "success"

    def has_step(self, step: str) -> bool:
        return any(s.step == step for s in self._steps)

    def record(self, step: str, duration_ms: float, **fields: Any) -> None:
        self._steps.append(
            _Step(
                step=step,
                duration_ms=float(duration_ms),
                timestamp=_iso_now(),
                fields={k: v for k, v in fields.items() if v is not None},
            )
        )

    @contextmanager
    def span(self, step: str, **end_fields: Any) -> Iterator[None]:
        """同步代码块耗时（毫秒）。"""
        t0 = time.perf_counter()
        err: BaseException | None = None
        try:
            yield
        except BaseException as e:
            err = e
            raise
        finally:
            ms = (time.perf_counter() - t0) * 1000
            extra = dict(end_fields)
            if err is not None:
                extra.setdefault("error", str(err))
            self.record(step, ms, **extra)

    def total_duration_ms(self) -> float:
        return (time.perf_counter() - self._t0) * 1000

    def to_dict(self) -> dict[str, Any]:
        steps_out: list[dict[str, Any]] = []
        for s in self._steps:
            row: dict[str, Any] = {
                "step": s.step,
                "duration_ms": round(s.duration_ms, 3),
                "timestamp": s.timestamp,
            }
            row.update(s.fields)
            steps_out.append(row)
        return {
            "trace_id": self.trace_id,
            "user_id": self.user_id,
            "session_id": self.session_id,
            "user_input": self.user_input,
            "timestamp": self.timestamp,
            "steps": steps_out,
            "total_duration_ms": round(self.total_duration_ms(), 3),
            "status": self.status,
        }
