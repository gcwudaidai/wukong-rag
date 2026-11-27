"""流式问答的 Redis 答案缓存。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from threading import Lock
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: Any | None = None
_client_lock = Lock()
_retry_after = 0.0
_RETRY_SECONDS = 30.0

_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def build_chart_cache_key(
    question: str,
    department_id: str,
    *,
    top_k: int | None = None,
    knowledge_base_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
) -> str:
    """按问题、部门、知识库、权限生成缓存键，避免不同角色复用答案。"""
    normalized = " ".join((question or "").split()).lower()
    payload = json.dumps(
        {
            "q": normalized,
            "d": (department_id or "").strip(),
            "kb": (knowledge_base_id or "").strip(),
            "k": int(top_k or settings.rag_top_k),
            "r": sorted(str(role) for role in (roles or [])),
            "c": str(clearance or ""),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"{settings.chart_cache_prefix}{digest}"


def _get_client() -> Any | None:
    """懒创建 Redis 客户端；连接失败时短路一段时间，避免每次请求都等超时。"""
    global _client, _retry_after
    if not settings.chart_cache_enabled:
        return None
    now = time.monotonic()
    if _client is None:
        if now < _retry_after:
            return None
        with _client_lock:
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
                    logger.info("Redis cache connected")
                except Exception as exc:  # noqa: BLE001 - 缓存不可用不应影响问答
                    _retry_after = now + _RETRY_SECONDS
                    logger.warning("Redis 不可用，暂时跳过缓存：%s", exc)
                    return None
    return _client


def cache_get(key: str) -> dict[str, Any] | None:
    """读取缓存；未命中、Redis 异常或数据损坏都返回 None。"""
    client = _get_client()
    if client is None:
        return None
    try:
        raw = client.get(key)
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取问答缓存失败：%s", exc)
        return None
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def cache_set(key: str, value: dict[str, Any]) -> bool:
    """写入缓存（带 TTL）；失败只记日志，不抛异常。"""
    client = _get_client()
    if client is None:
        return False
    try:
        client.setex(
            key,
            max(60, int(settings.chart_cache_ttl_seconds)),
            json.dumps(value, ensure_ascii=False),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("写入问答缓存失败：%s", exc)
        return False


def cache_ping() -> bool:
    """健康检查用：缓存是否可用。"""
    client = _get_client()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:  # noqa: BLE001
        return False


def close_cache() -> None:
    """关闭 Redis 连接。"""
    global _client
    with _client_lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
            _client = None


def reset_cache() -> None:
    """测试用：清空客户端与熔断时间。"""
    global _client, _retry_after
    close_cache()
    _retry_after = 0.0
