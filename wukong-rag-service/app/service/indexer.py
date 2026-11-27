"""文档切片索引：上传写入、删除清理、移动重建。

向量索引：Milvus；词法索引：Elasticsearch（ES_ENABLED=true 时）。
"""

from __future__ import annotations

import logging

from app.core.config import settings
from app.datas import mymilvus
from app.datas.metadata_store import metadata_store

logger = logging.getLogger(__name__)


def index_document(doc_id: str) -> int:
    """从 PostgreSQL 读取文档切片，写入 Milvus 与 Elasticsearch。"""
    document = metadata_store.get_document(doc_id)
    if document is None:
        return 0
    chunks = metadata_store.get_chunks(doc_id)
    if not chunks:
        return 0
    count = mymilvus.add_documents(chunks)
    if settings.es_enabled:
        from app.datas import es_store

        es_store.index_chunks(chunks)
    return count


def remove_document_vectors(doc_id: str) -> int:
    """删除文档在 Milvus/ES 的索引；失败不阻断元数据删除。"""
    removed = 0
    try:
        removed = mymilvus.delete_by_doc_id(doc_id)
    except Exception as exc:  # noqa: BLE001 - 删除元数据不能被向量库阻塞
        logger.warning("删除文档 Milvus 向量失败（doc_id=%s）：%s", doc_id, exc)
    if settings.es_enabled:
        try:
            from app.datas import es_store

            es_store.delete_by_doc_id(doc_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("删除文档 ES 索引失败（doc_id=%s）：%s", doc_id, exc)
    return removed


def remove_knowledge_base_vectors(knowledge_base_id: str) -> int:
    removed = 0
    try:
        removed = mymilvus.delete_by_knowledge_base(knowledge_base_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("删除知识库 Milvus 向量失败（kb=%s）：%s", knowledge_base_id, exc)
    if settings.es_enabled:
        try:
            from app.datas import es_store

            es_store.delete_by_knowledge_base(knowledge_base_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("删除知识库 ES 索引失败（kb=%s）：%s", knowledge_base_id, exc)
    return removed


def reindex_document(doc_id: str) -> int:
    """移动/重建：先删旧向量与 ES 文档，再按新元数据写入。"""
    remove_document_vectors(doc_id)
    return index_document(doc_id)


def rebuild_es_index() -> None:
    """按 PostgreSQL 切片全量重建 ES BM25 索引；ES 未启用时跳过。"""
    if not settings.es_enabled:
        return
    from app.datas import es_store

    es_store.recreate_index()
    total = 0
    for document in metadata_store.list_documents():
        doc_id = str(document.get("id") or "")
        if not doc_id:
            continue
        chunks = metadata_store.get_chunks(doc_id)
        if chunks:
            total += es_store.index_chunks(chunks)
    logger.info("Elasticsearch rebuild finished: %s chunks", total)


def rebuild_collection_for_acl() -> None:
    """Detect the legacy schema and rebuild/reindex instead of failing silently."""
    fields = mymilvus.collection_fields()
    required = {"security_level", "acl_roles"}
    if not fields or required <= fields:
        return
    logger.warning(
        "Milvus collection %s misses ACL fields %s; rebuilding",
        mymilvus.settings.milvus_collection,
        sorted(required - fields),
    )
    mymilvus.drop_collection()
    mymilvus.ensure_collection(force=True)
    documents = metadata_store.list_documents()
    for document in documents:
        doc_id = str(document.get("id") or "")
        if doc_id:
            try:
                index_document(doc_id)
            except Exception as exc:  # noqa: BLE001
                logger.error("Reindex failed for %s: %s", doc_id, exc)
    logger.info("Milvus ACL rebuild finished for %s documents", len(documents))
