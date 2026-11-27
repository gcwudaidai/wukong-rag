"""L1 服务端语义缓存。

缓存键的灵魂不是问题文本，而是“tenant + 权限位 + 知识库 + top_k”：
同权限范围的用户可以复用，不同部门/角色/密级的用户绝不复用。
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from threading import Lock
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: Any | None = None
_lock = Lock()
_retry_after = 0.0
_RETRY_SECONDS = 30.0


def permission_scope(
    *,
    department_id: str,
    knowledge_base_id: str | None,
    roles: list[str] | None,
    clearance: str | None,
    top_k: int | None = None,
) -> str:
    """权限分片：tenant=部门，权限位=roles+clearance，不含 user id。"""
    payload = json.dumps(
        {
            "d": (department_id or "").strip(),
            "kb": (knowledge_base_id or "").strip(),
            "r": sorted({str(x) for x in (roles or [])}),
            "c": str(clearance or "").strip(),
            "k": int(top_k or settings.rag_top_k),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _get_client() -> Any | None:
    global _client, _retry_after
    if not settings.semantic_cache_enabled:
        return None
    now = time.monotonic()
    if _client is None:
        if now < _retry_after:
            return None
        with _lock:
            if _client is None:
                if now < _retry_after:
                    return None
                try:
                    import redis

                    client = redis.Redis.from_url(
                        settings.redis_url,
                        decode_responses=True,
                        socket_connect_timeout=1.0,
                        socket_timeout=1.0,
                    )
                    client.ping()
                    _client = client
                except Exception as exc:  # noqa: BLE001 - 缓存故障不影响问答
                    _retry_after = now + _RETRY_SECONDS
                    logger.warning("语义缓存 Redis 不可用，跳过：%s", exc)
                    return None
    return _client


def _embedding(text: str) -> list[float] | None:
    try:
        from app.service.embeddings import embed_query

        return embed_query(text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义缓存向量化失败，跳过：%s", exc)
        return None


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return -1.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return -1.0
    return dot / (na * nb)


def _index_key(scope: str) -> str:
    return f"{settings.semantic_cache_prefix}index:{scope}"


def _entry_prefix(scope: str) -> str:
    return f"{settings.semantic_cache_prefix}entry:{scope}:"


def lookup(question: str, scope: str) -> dict[str, Any] | None:
    """返回 {"value":..., "question":..., "similarity":...}；未命中返回 None。"""
    client = _get_client()
    if client is None or not (question or "").strip():
        return None
    try:
        if int(client.scard(_index_key(scope))) == 0:
            return None
        query_vec = _embedding(question)
        if query_vec is None:
            return None
        ids = list(client.smembers(_index_key(scope)))[: settings.semantic_cache_max_entries]
        if not ids:
            return None
        raw_values = client.mget([_entry_prefix(scope) + item for item in ids])
        best: tuple[float, dict[str, Any]] | None = None
        threshold = float(settings.semantic_cache_threshold)
        for raw in raw_values:
            if not raw:
                continue
            try:
                entry = json.loads(raw)
                vec = entry.get("embedding") or []
                similarity = _cosine(query_vec, vec)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if similarity >= threshold and (best is None or similarity > best[0]):
                best = (similarity, entry)
        if best is None:
            return None
        similarity, entry = best
        value = entry.get("value")
        if not isinstance(value, dict):
            return None
        return {
            "value": value,
            "question": entry.get("question") or "",
            "similarity": round(similarity, 4),
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义缓存查询失败，跳过：%s", exc)
        return None


def store(question: str, scope: str, value: dict[str, Any]) -> bool:
    """缓存成功答案；entry 的 embedding 用于后续语义命中。"""
    client = _get_client()
    if client is None or not (question or "").strip() or not value.get("answer"):
        return False
    try:
        query_vec = _embedding(question)
        if query_vec is None:
            return False
        entry_id = hashlib.sha256(f"{scope}:{question}".encode("utf-8")).hexdigest()[:20]
        entry_key = _entry_prefix(scope) + entry_id
        ttl = max(60, int(settings.chart_cache_ttl_seconds))
        payload = {
            "question": question,
            "embedding": query_vec,
            "value": value,
            "created_at": time.time(),
        }
        client.setex(entry_key, ttl, json.dumps(payload, ensure_ascii=False))
        index_key = _index_key(scope)
        client.sadd(index_key, entry_id)
        client.expire(index_key, ttl)
        # 控制单权限分片的条目数，淘汰随机旧条目。
        if int(client.scard(index_key)) > int(settings.semantic_cache_max_entries):
            for stale in client.spop(index_key, count=1) or []:
                client.delete(_entry_prefix(scope) + str(stale))
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义缓存写入失败，跳过：%s", exc)
        return False


def close() -> None:
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
            _client = None


def reset() -> None:
    """测试用：清空客户端与熔断。"""
    global _client, _retry_after
    close()
    _retry_after = 0.0
