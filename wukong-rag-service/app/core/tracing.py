"""轻量级请求级 trace：不依赖外部 APM，traceId + 阶段 span 足够串起问答链路。"""

from __future__ import annotations

import contextvars
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class Span:
    name: str
    start_ms: float
    end_ms: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float | None:
        if self.end_ms is None:
            return None
        return round(self.end_ms - self.start_ms, 3)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "duration_ms": self.duration_ms,
            "attributes": self.attributes,
        }


@dataclass
class Trace:
    trace_id: str
    started_ms: float
    spans: list[Span] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "total_ms": round(time.perf_counter() * 1000 - self.started_ms, 3),
            "spans": [span.as_dict() for span in self.spans],
        }


_current: contextvars.ContextVar[Trace | None] = contextvars.ContextVar(
    "wukong_trace", default=None
)


def _new_id() -> str:
    return f"trc_{uuid.uuid4().hex[:16]}"


def start_trace(trace_id: str | None = None) -> Trace:
    """开始或复用 trace；上游 X-Trace-ID 只接受安全字符。"""
    candidate = (trace_id or "").strip()
    if not candidate or len(candidate) > 80 or not all(
        ch.isalnum() or ch in "-_." for ch in candidate
    ):
        candidate = _new_id()
    trace = Trace(trace_id=candidate, started_ms=time.perf_counter() * 1000)
    _current.set(trace)
    return trace


def current_trace() -> Trace | None:
    return _current.get()


def get_trace_id() -> str | None:
    trace = current_trace()
    return trace.trace_id if trace else None


def reset_trace() -> None:
    _current.set(None)


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Span]:
    """记录一个阶段；没有 trace 时也安全地作为 no-op 使用。"""
    trace = current_trace()
    if trace is None:
        yield Span(name=name, start_ms=time.perf_counter() * 1000)
        return
    item = Span(name=name, start_ms=time.perf_counter() * 1000, attributes=attributes)
    trace.spans.append(item)
    try:
        yield item
    finally:
        item.end_ms = time.perf_counter() * 1000


def trace_payload() -> dict[str, Any] | None:
    trace = current_trace()
    return trace.as_dict() if trace else None
