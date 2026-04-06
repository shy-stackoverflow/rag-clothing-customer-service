"""可观测性：请求级链路追踪与耗时统计。"""

from app.observability.request_trace import RequestTrace, new_trace_id

__all__ = ["RequestTrace", "new_trace_id"]
