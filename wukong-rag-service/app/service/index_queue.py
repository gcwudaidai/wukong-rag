"""Redis Queue 增量索引任务。

上传只负责落元数据并返回；向量/BM25 索引由 RQ worker 异步完成。
Redis 或 rq 不可用时由调用方回退同步索引，避免阻塞上传。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis = None
_queue = None


def _connection():
    global _redis
    if _redis is None:
        from redis import Redis

        _redis = Redis.from_url(settings.redis_url, decode_responses=False, socket_connect_timeout=2)
    return _redis


def get_queue():
    global _queue
    if _queue is None:
        from rq import Queue

        _queue = Queue(
            settings.index_queue_name,
            connection=_connection(),
            default_timeout=max(30, settings.index_queue_timeout_seconds),
        )
    return _queue


def run_index_job(doc_id: str, action: str = "index") -> int:
    """Worker 入口；action: index/reindex。"""
    from app.service.indexer import index_document, reindex_document

    if action == "reindex":
        return reindex_document(doc_id)
    return index_document(doc_id)


def enqueue_index(doc_id: str, *, action: str = "index") -> bool:
    """入队成功返回 True；失败/未启用返回 False，由调用方回退同步。"""
    if not settings.index_queue_enabled:
        return False
    try:
        from rq import Retry

        get_queue().enqueue(
            run_index_job,
            doc_id,
            action,
            job_timeout=max(60, settings.index_queue_timeout_seconds),
            result_ttl=0,
            failure_ttl=86_400,
            retry=Retry(max=3, interval=[10, 30, 60]),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("索引任务入队失败，回退同步：doc=%s err=%s", doc_id, exc)
        return False


def queue_stats() -> dict[str, Any]:
    try:
        queue = get_queue()
        return {
            "enabled": bool(settings.index_queue_enabled),
            "name": settings.index_queue_name,
            "queued": len(queue),
            "failed": len(queue.failed_job_registry),
            "started": len(queue.started_job_registry),
        }
    except Exception as exc:  # noqa: BLE001
        return {"enabled": bool(settings.index_queue_enabled), "error": str(exc)}
