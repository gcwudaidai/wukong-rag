"""Elasticsearch BM25 词法召回。

与 Milvus 稠密召回并行：ES 只负责切片正文/标题的 BM25 排序，
不存向量、不生成答案。ES 不可用时由 retrieval 自动回退 PostgreSQL BM25。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Iterable

from app.core.config import settings

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_client: Any | None = None

INDEX_MAPPING: dict[str, Any] = {
    "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "analysis": {
            "analyzer": {
                "zh_bm25": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase"],
                }
            }
        },
    },
    "mappings": {
        "properties": {
            "chunk_id": {"type": "keyword"},
            "doc_id": {"type": "keyword"},
            "content": {"type": "text", "analyzer": "zh_bm25"},
            "title": {"type": "text", "analyzer": "zh_bm25"},
            "department_id": {"type": "keyword"},
            "knowledge_base_id": {"type": "keyword"},
            "knowledge_base_name": {"type": "keyword"},
            "file_name": {"type": "keyword"},
            "security_level": {"type": "keyword"},
            "acl_roles": {"type": "keyword"},
            "page": {"type": "integer"},
            "tokens": {"type": "integer"},
            "strategy": {"type": "keyword"},
            "source": {"type": "keyword"},
            "created_at": {"type": "keyword"},
        }
    },
}


class ElasticsearchUnavailable(RuntimeError):
    """ES 未启用或连接失败。"""


def _make_client():
    try:
        from elasticsearch import Elasticsearch
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise ElasticsearchUnavailable("未安装 elasticsearch 客户端") from exc

    kwargs: dict[str, Any] = {
        "hosts": [settings.es_url],
        "request_timeout": 5,
        "retry_on_timeout": True,
        "max_retries": 1,
    }
    if settings.es_username:
        kwargs["basic_auth"] = (settings.es_username, settings.es_password)
    return Elasticsearch(**kwargs)


def get_client():
    global _client
    if not settings.es_enabled:
        raise ElasticsearchUnavailable("ES_ENABLED=false")
    if _client is None:
        with _lock:
            if _client is None:
                _client = _make_client()
    return _client


def reset_client() -> None:
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
        _client = None


def health() -> bool:
    try:
        return bool(get_client().ping())
    except Exception:  # noqa: BLE001
        return False


def ensure_index() -> None:
    client = get_client()
    if client.indices.exists(index=settings.es_index):
        return
    with _lock:
        if not client.indices.exists(index=settings.es_index):
            client.indices.create(index=settings.es_index, **INDEX_MAPPING)
            logger.info("created Elasticsearch index %s", settings.es_index)


def _doc(chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": str(chunk.get("chunk_id") or chunk.get("id") or ""),
        "doc_id": str(chunk.get("doc_id") or ""),
        "content": str(chunk.get("content") or ""),
        "title": str(chunk.get("title") or ""),
        "department_id": str(chunk.get("department_id") or ""),
        "knowledge_base_id": str(chunk.get("knowledge_base_id") or ""),
        "knowledge_base_name": str(chunk.get("knowledge_base_name") or ""),
        "file_name": str(chunk.get("file_name") or ""),
        "security_level": str(chunk.get("security_level") or "internal"),
        "acl_roles": list(chunk.get("acl_roles") or ["all"]),
        "page": max(1, int(chunk.get("page") or 1)),
        "tokens": max(0, int(chunk.get("tokens") or 0)),
        "strategy": str(chunk.get("strategy") or ""),
        "source": str(chunk.get("source") or (chunk.get("permission") or {}).get("source") or "document_upload"),
        "created_at": str(chunk.get("created_at") or ""),
    }


def index_chunks(chunks: Iterable[dict[str, Any]]) -> int:
    """批量 upsert 切片；返回成功条数。"""
    from elasticsearch import helpers

    ensure_index()
    actions: list[dict[str, Any]] = []
    for chunk in chunks:
        document = _doc(chunk)
        if not document["chunk_id"]:
            continue
        actions.append(
            {
                "_op_type": "index",
                "_index": settings.es_index,
                "_id": document["chunk_id"],
                "_source": document,
            }
        )
    if not actions:
        return 0
    success, errors = helpers.bulk(
        get_client(),
        actions,
        stats_only=True,
        raise_on_error=False,
        request_timeout=30,
        refresh=True,
    )
    if errors:
        logger.warning("ES bulk index had %s errors", errors)
    return int(success or 0)


def delete_by_doc_id(doc_id: str) -> int:
    return _delete_by_query({"term": {"doc_id": str(doc_id)}})


def delete_by_knowledge_base(knowledge_base_id: str) -> int:
    return _delete_by_query({"term": {"knowledge_base_id": str(knowledge_base_id)}})


def _delete_by_query(query: dict[str, Any]) -> int:
    try:
        ensure_index()
        result = get_client().delete_by_query(
            index=settings.es_index,
            query=query,
            refresh=True,
            conflicts="proceed",
            request_timeout=30,
        )
        return int((result or {}).get("deleted") or 0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ES delete_by_query failed: %s", exc)
        return 0


def search(
    query: str,
    *,
    department_id: str | None,
    top_k: int,
    knowledge_base_id: str | None = None,
    allowed_clearances: list[str] | None = None,
    cross_department: bool = False,
) -> list[dict[str, Any]]:
    """BM25 检索；返回与 dense/BM25 相同的切片字典，lexical_score 为 ES _score。"""
    if not (query or "").strip():
        return []
    ensure_index()
    filters: list[dict[str, Any]] = []
    if department_id and not cross_department:
        filters.append({"term": {"department_id": department_id}})
    if knowledge_base_id:
        filters.append({"term": {"knowledge_base_id": knowledge_base_id}})
    if allowed_clearances:
        filters.append({"terms": {"security_level": allowed_clearances}})

    body = {
        "query": {
            "bool": {
                "must": [
                    {
                        "multi_match": {
                            "query": query,
                            "fields": ["content", "title^0.3"],
                            "type": "best_fields",
                            "operator": "or",
                        }
                    }
                ],
                "filter": filters,
            }
        },
        "size": max(1, top_k),
        "sort": [{"_score": {"order": "desc"}}],
    }
    response = get_client().search(index=settings.es_index, **body)
    hits = (response or {}).get("hits", {}).get("hits", []) or []
    items: list[dict[str, Any]] = []
    for hit in hits:
        source = dict(hit.get("_source") or {})
        source["chunk_id"] = source.get("chunk_id") or hit.get("_id")
        source["lexical_score"] = float(hit.get("_score") or 0.0)
        source["score"] = float(hit.get("_score") or 0.0)
        items.append(source)
    return items


def recreate_index() -> None:
    ensure_index()
    try:
        get_client().indices.delete(index=settings.es_index, ignore_unavailable=True)
    finally:
        ensure_index()


def index_stats() -> dict[str, Any]:
    try:
        ensure_index()
        result = get_client().indices.stats(index=settings.es_index)
        return {"count": int(result["_all"]["primaries"]["docs"]["count"]), "index": settings.es_index}
    except Exception as exc:  # noqa: BLE001
        return {"count": 0, "index": settings.es_index, "error": str(exc)}
