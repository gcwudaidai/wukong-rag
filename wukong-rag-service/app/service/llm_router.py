"""统一 LLM Router：复杂度分级、降级链与 token 成本核算。"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.models.basemodel import BaseLLM, get_dllm, get_qllm


@dataclass(frozen=True)
class LLMRoute:
    requested_model: str
    reason: str
    candidates: tuple[tuple[str, BaseLLM], ...]


def route_for_complexity(complexity: float) -> LLMRoute:
    """便宜模型优先；复杂问题才上 qllm；qllm 不可用时降级到 dllm。"""
    requested = "qllm" if complexity >= settings.rag_complexity_threshold else "dllm"
    if requested == "qllm":
        return LLMRoute(
            requested_model="qllm",
            reason=f"complexity={complexity:.2f}>=threshold={settings.rag_complexity_threshold:.2f}",
            candidates=(("qllm", get_qllm()), ("dllm", get_dllm())),
        )
    return LLMRoute(
        requested_model="dllm",
        reason=f"complexity={complexity:.2f}<threshold={settings.rag_complexity_threshold:.2f}",
        candidates=(("dllm", get_dllm()),),
    )


def price_per_1k(model: str) -> float:
    if model == "qllm":
        return max(0.0, float(settings.qllm_cost_per_1k))
    if model == "dllm":
        return max(0.0, float(settings.dllm_cost_per_1k))
    return 0.0


def estimate_cost(model: str, total_tokens: int) -> float:
    return round(total_tokens / 1000.0 * price_per_1k(model), 6)
