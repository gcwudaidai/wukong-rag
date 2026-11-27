"""精排：本地 BGE-Reranker（默认优先）或 DashScope gte-rerank-v2。

调用方在失败时回退 RRF 融合顺序。BGE 模型只从本地目录加载，
禁止访问 HuggingFace/ModelScope（local_files_only）。
"""

from __future__ import annotations

import logging
import math
import threading
from typing import Any, Sequence

from app.core.config import settings

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_bge_model: Any | None = None


class RerankError(RuntimeError):
    """精排调用失败。"""


def _value(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


def _bge_cross_encoder():
    global _bge_model
    if _bge_model is None:
        with _lock:
            if _bge_model is None:
                import os

                from sentence_transformers import CrossEncoder

                path = settings.bge_reranker_model_path
                if not path:
                    raise RerankError("未配置 BGE_RERANKER_MODEL_PATH")
                if not os.path.isdir(path):
                    raise RerankError(f"BGE-Reranker 本地目录不存在：{path}")
                os.environ.setdefault("HF_HUB_OFFLINE", "1")
                os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                _bge_model = CrossEncoder(
                    path,
                    max_length=max(64, settings.bge_reranker_max_length),
                    device="cpu",
                    local_files_only=True,
                )
    return _bge_model


def _bge_rerank(query: str, documents: Sequence[str], top_n: int) -> list[dict[str, Any]]:
    model = _bge_cross_encoder()
    pairs = [[query, doc] for doc in documents]
    with _lock:
        raw = model.predict(
            pairs,
            batch_size=8,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
    scores = [float(value) for value in raw]
    ranked = sorted(
        ({"index": index, "relevance_score": _sigmoid(score)} for index, score in enumerate(scores)),
        key=lambda item: item["relevance_score"],
        reverse=True,
    )
    return ranked[: max(1, min(top_n, len(ranked)))]


def _dashscope_rerank(query: str, documents: Sequence[str], top_n: int) -> list[dict[str, Any]]:
    if not settings.dashscope_api_key:
        return []
    try:
        from dashscope import TextReRank

        response = TextReRank.call(
            model=settings.dashscope_rerank_model,
            query=query,
            documents=list(documents),
            top_n=max(1, min(top_n, len(documents))),
            return_documents=False,
            api_key=settings.dashscope_api_key,
        )
    except Exception as exc:  # noqa: BLE001
        raise RerankError(f"DashScope 精排调用失败：{exc}") from exc

    status_code = _value(response, "status_code", 0)
    if status_code != 200:
        message = _value(response, "message", "") or _value(response, "code", "")
        raise RerankError(f"DashScope 精排返回 {status_code}：{message}")
    output = _value(response, "output", {}) or {}
    results = _value(output, "results", []) or []
    normalized: list[dict[str, Any]] = []
    for item in results:
        index = _value(item, "index")
        if index is None:
            continue
        normalized.append(
            {
                "index": int(index),
                "relevance_score": float(_value(item, "relevance_score", 0.0)),
            }
        )
    normalized.sort(key=lambda item: item["relevance_score"], reverse=True)
    return normalized


def rerank_documents(
    query: str,
    documents: Sequence[str],
    *,
    top_n: int | None = None,
) -> list[dict[str, Any]]:
    """返回 [{index, relevance_score}]（按相关性降序）；失败抛 RerankError。"""
    docs = [str(text or "") for text in documents]
    if not docs:
        return []
    limit = max(1, min(top_n or settings.rerank_top_n, len(docs)))
    provider = (settings.rerank_provider or "dashscope").strip().lower()
    if provider == "bge":
        return _bge_rerank(query, docs, limit)
    if provider == "none":
        return []
    return _dashscope_rerank(query, docs, limit)


def rerank_status() -> dict[str, Any]:
    provider = (settings.rerank_provider or "dashscope").strip().lower()
    if provider == "bge":
        import os

        return {
            "provider": "bge",
            "model": settings.bge_reranker_model_path,
            "available": bool(settings.bge_reranker_model_path)
            and os.path.isdir(settings.bge_reranker_model_path),
        }
    if provider == "dashscope":
        return {
            "provider": "dashscope",
            "model": settings.dashscope_rerank_model,
            "available": bool(settings.dashscope_api_key),
        }
    return {"provider": provider, "available": False}
