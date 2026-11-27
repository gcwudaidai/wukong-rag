"""极简可观测事件：把每次问答的缓存命中与降级结果写入 MongoDB，供看板聚合。

这里不引入 Prometheus/OpenTelemetry，避免给现有零出网部署增加依赖；事件按 trace_id
串联，字段与 `/api/query`、`/api/chart` 的响应保持一致。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from app.datas.mongo import get_observability_events

def _events():
    return get_observability_events()


def record_chart(
    *,
    trace_id: str,
    user_id: str,
    cache: str,
    latency_ms: float,
    model: str = "",
    degradations: list[str] | None = None,
    token_usage: dict[str, Any] | None = None,
    cost: float = 0.0,
    semantic_similarity: float | None = None,
) -> None:
    """写入一条问答事件；失败不影响主流程。"""
    try:
        _events().insert_one(
            {
                "trace_id": trace_id,
                "user_id": user_id,
                "cache": cache,
                "latency_ms": max(0.0, float(latency_ms)),
                "model": model,
                "degradations": list(degradations or []),
                "token_usage": dict(token_usage or {}),
                "cost": float(cost or 0.0),
                "semantic_similarity": semantic_similarity,
                "created_at": datetime.now(UTC),
            }
        )
    except Exception:  # noqa: BLE001 - 可观测不能反噬业务
        return


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * p)))
    return round(ordered[index], 2)


def summary(hours: int = 24) -> dict[str, Any]:
    hours = max(1, min(24 * 30, int(hours)))
    since = datetime.now(UTC) - timedelta(hours=hours)
    docs = list(_events().find({"created_at": {"$gte": since}}))
    caches = Counter(str(d.get("cache") or "unknown") for d in docs)
    degradations = Counter(
        str(tag) for d in docs for tag in (d.get("degradations") or [])
    )
    latencies = [float(d.get("latency_ms") or 0.0) for d in docs]
    tokens = sum(
        int((d.get("token_usage") or {}).get("total_tokens") or 0) for d in docs
    )
    cost = round(sum(float(d.get("cost") or 0.0) for d in docs), 6)
    total = len(docs)
    degraded = sum(1 for d in docs if d.get("degradations"))
    alerts: list[str] = []
    if total and degraded / total > 0.05:
        alerts.append(f"降级率 {degraded / total:.1%} 超过 5%")
    p95 = _pct(latencies, 0.95)
    if p95 > 2000:
        alerts.append(f"P95 延迟 {p95:.0f}ms 超过 2000ms")
    return {
        "hours": hours,
        "requests": total,
        "cache": dict(caches),
        "cache_hit_rate": round(
            (caches.get("l1_exact", 0) + caches.get("l1_semantic", 0)) / total, 4
        )
        if total
        else 0.0,
        "degraded_requests": degraded,
        "degradations": dict(degradations),
        "tokens": tokens,
        "cost": cost,
        "latency_ms": {
            "p50": _pct(latencies, 0.50),
            "p95": p95,
            "p99": _pct(latencies, 0.99),
        },
        "alerts": alerts,
        "sla_targets": {"p50_ms": 350, "first_token_ms": 100},
    }
