"""Milvus 向量库封装（单例）。

集合 ``wukog_collection`` 的字段：
- id / vector / content / doc_id / chunk_index / title
- department_id / knowledge_base_id / knowledge_base_name / file_name
- page / tokens / strategy / created_at / metadata(JSON)

检索时按 ``department_id`` 做 ACL 过滤，避免不同部门互相召回。
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Sequence

from app.core.access import is_super_admin
from app.core.config import settings

logger = logging.getLogger(__name__)

_ID_MAX = 64
_NAME_MAX = 255
_CONTENT_MAX = 20_000
_METADATA_MAX = 8_000

_client = None
_client_lock = threading.RLock()
_collection_ready = False


class VectorStoreError(RuntimeError):
    """Milvus 不可用或向量读写失败。"""


def _quote(value: str) -> str:
    """Milvus 过滤表达式里的字符串字面量转义。"""
    return json.dumps(str(value), ensure_ascii=False)


def _truncate(value: Any, limit: int) -> str:
    text = str(value or "")
    return text if len(text) <= limit else text[:limit]


def get_milvus_client():
    """懒创建 Milvus 客户端；连接失败时抛 VectorStoreError。"""
    global _client
    if _client is not None:
        return _client

    with _client_lock:
        if _client is not None:
            return _client
        try:
            from pymilvus import MilvusClient

            kwargs: dict[str, Any] = {"uri": settings.milvus_uri}
            if settings.milvus_token:
                kwargs["token"] = settings.milvus_token
            _client = MilvusClient(**kwargs)
            # 提前触发一次连接，避免第一次写入时才暴露配置错误。
            _client.list_collections()
        except Exception as exc:  # noqa: BLE001 - 统一转成业务异常
            _client = None
            raise VectorStoreError(
                f"无法连接 Milvus（{settings.milvus_uri}）：{exc}"
            ) from exc
        return _client


def collection_fields() -> set[str]:
    """Return the field names of the current collection (empty if missing)."""
    client = get_milvus_client()
    name = settings.milvus_collection
    if not client.has_collection(collection_name=name):
        return set()
    description = client.describe_collection(collection_name=name)
    return {
        str(field.get("name") or "")
        for field in (description.get("fields") or [])
        if isinstance(field, dict)
    }


def drop_collection() -> None:
    """Drop the vector collection (used only by the explicit ACL migration)."""
    global _collection_ready
    with _client_lock:
        client = get_milvus_client()
        name = settings.milvus_collection
        if client.has_collection(collection_name=name):
            client.drop_collection(collection_name=name)
        _collection_ready = False


def _schema():
    from pymilvus import DataType

    client = get_milvus_client()
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(
        field_name="id",
        datatype=DataType.VARCHAR,
        is_primary=True,
        max_length=_ID_MAX,
        description="切片 ID（chunk_xxx）",
    )
    schema.add_field(
        field_name="vector",
        datatype=DataType.FLOAT_VECTOR,
        dim=settings.embedding_dim,
        description="BGE 归一化向量",
    )
    schema.add_field(
        field_name="content",
        datatype=DataType.VARCHAR,
        max_length=65_535,
        description="切片正文",
    )
    schema.add_field(
        field_name="doc_id",
        datatype=DataType.VARCHAR,
        max_length=_ID_MAX,
        description="文档 ID",
    )
    schema.add_field(
        field_name="chunk_index",
        datatype=DataType.INT64,
        description="切片序号（从 1 开始）",
    )
    schema.add_field(
        field_name="title",
        datatype=DataType.VARCHAR,
        max_length=512,
        description="章节标题",
    )
    schema.add_field(
        field_name="department_id",
        datatype=DataType.VARCHAR,
        max_length=_ID_MAX,
        description="ACL 部门 ID",
    )
    schema.add_field(
        field_name="knowledge_base_id",
        datatype=DataType.VARCHAR,
        max_length=_ID_MAX,
        description="知识库 ID",
    )
    schema.add_field(
        field_name="knowledge_base_name",
        datatype=DataType.VARCHAR,
        max_length=_NAME_MAX,
        description="知识库名称",
    )
    schema.add_field(
        field_name="security_level",
        datatype=DataType.VARCHAR,
        max_length=32,
        description="密级：public/internal/confidential/regulation",
    )
    schema.add_field(
        field_name="acl_roles",
        datatype=DataType.ARRAY,
        element_type=DataType.VARCHAR,
        max_capacity=16,
        max_length=32,
        description="可检索该切片的角色集合",
    )
    schema.add_field(
        field_name="file_name",
        datatype=DataType.VARCHAR,
        max_length=_NAME_MAX,
        description="原始文件名",
    )
    schema.add_field(field_name="page", datatype=DataType.INT64, description="页码")
    schema.add_field(field_name="tokens", datatype=DataType.INT64, description="估算 token 数")
    schema.add_field(
        field_name="strategy",
        datatype=DataType.VARCHAR,
        max_length=32,
        description="切片策略",
    )
    schema.add_field(
        field_name="created_at",
        datatype=DataType.VARCHAR,
        max_length=40,
        description="创建时间 ISO",
    )
    schema.add_field(
        field_name="metadata",
        datatype=DataType.JSON,
        description="完整切片元数据（含 permission）",
    )
    return schema


def ensure_collection(force: bool = False) -> None:
    """幂等创建集合并加载到内存。"""
    global _collection_ready
    if _collection_ready and not force:
        return

    with _client_lock:
        if _collection_ready and not force:
            return
        client = get_milvus_client()
        name = settings.milvus_collection
        if not client.has_collection(collection_name=name):
            index_params = client.prepare_index_params()
            index_params.add_index(
                field_name="vector",
                index_type=settings.milvus_index_type,
                metric_type=settings.milvus_metric_type,
            )
            client.create_collection(
                collection_name=name,
                schema=_schema(),
                index_params=index_params,
                consistency_level="Strong",
            )
            logger.info("已创建 Milvus 集合 %s", name)
        try:
            client.load_collection(collection_name=name)
        except Exception as exc:  # noqa: BLE001 - 兼容已加载/自动加载的版本
            logger.debug("Milvus load_collection 跳过：%s", exc)
        _collection_ready = True


def _to_entity(chunk: dict[str, Any], vector: Sequence[float]) -> dict[str, Any]:
    chunk_id = str(chunk.get("id") or "")
    if not chunk_id:
        raise VectorStoreError("切片缺少 id，无法写入 Milvus")
    content = _truncate(chunk.get("content"), _CONTENT_MAX)
    if not content.strip():
        raise VectorStoreError(f"切片 {chunk_id} 内容为空")
    metadata = {
        key: chunk.get(key)
        for key in (
            "id",
            "doc_id",
            "index",
            "title",
            "content",
            "tokens",
            "page",
            "strategy",
            "params",
            "knowledge_base_id",
            "knowledge_base_name",
            "department_id",
            "department_name",
            "permission",
            "security_level",
            "acl_roles",
            "file_name",
            "ext",
            "created_at",
        )
    }
    roles = [str(role) for role in (chunk.get("acl_roles") or ["all"])][:16]
    return {
        "id": chunk_id,
        "vector": list(vector),
        "content": content,
        "doc_id": _truncate(chunk.get("doc_id"), _ID_MAX),
        "chunk_index": int(chunk.get("index") or 1),
        "title": _truncate(chunk.get("title"), 512),
        "department_id": _truncate(chunk.get("department_id"), _ID_MAX),
        "knowledge_base_id": _truncate(chunk.get("knowledge_base_id"), _ID_MAX),
        "knowledge_base_name": _truncate(chunk.get("knowledge_base_name"), _NAME_MAX),
        "security_level": _truncate(chunk.get("security_level") or "internal", 32),
        "acl_roles": roles,
        "file_name": _truncate(chunk.get("file_name"), _NAME_MAX),
        "page": max(1, int(chunk.get("page") or 1)),
        "tokens": max(0, int(chunk.get("tokens") or 0)),
        "strategy": _truncate(chunk.get("strategy"), 32),
        "created_at": _truncate(chunk.get("created_at"), 40),
        "metadata": metadata,
    }


def add_documents(chunks: Sequence[dict[str, Any]], *, flush: bool = True) -> int:
    """把切片向量化并 upsert 到 Milvus；失败抛 VectorStoreError。

    同一 chunk_id 重复写入是幂等的（upsert），适合重跑上传或重建索引。
    """
    from app.service.embeddings import embed_documents

    items = [chunk for chunk in chunks if str(chunk.get("content") or "").strip()]
    if not items:
        return 0

    ensure_collection()
    client = get_milvus_client()
    total = 0
    batch_size = max(1, settings.embedding_batch_size)
    try:
        for start in range(0, len(items), batch_size):
            batch = items[start : start + batch_size]
            #**批量取出每一段切片文字、裁掉超长部分，然后一次性转成向量**。
            vectors = embed_documents(
                [_truncate(chunk.get("content"), _CONTENT_MAX) for chunk in batch]
            )
            if len(vectors) != len(batch):
                raise VectorStoreError("向量化结果数量与切片数量不一致")
            entities = [
                _to_entity(chunk, vector) for chunk, vector in zip(batch, vectors)
            ]
            client.upsert(collection_name=settings.milvus_collection, data=entities)
            total += len(entities)
        if flush:
            client.flush(collection_name=settings.milvus_collection)
        return total
    except VectorStoreError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise VectorStoreError(f"写入 Milvus 失败：{exc}") from exc


def _hit_to_item(hit: dict[str, Any]) -> dict[str, Any]:
    entity = hit.get("entity") or {}
    metadata = entity.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    chunk_id = str(entity.get("id") or metadata.get("id") or hit.get("id") or "")
    content = str(entity.get("content") or metadata.get("content") or "")
    return {
        "chunk_id": chunk_id,
        "doc_id": str(entity.get("doc_id") or metadata.get("doc_id") or ""),
        "index": int(entity.get("chunk_index") or metadata.get("index") or 1),
        "title": str(entity.get("title") or metadata.get("title") or ""),
        "content": content,
        "page": int(entity.get("page") or metadata.get("page") or 1),
        "tokens": int(entity.get("tokens") or metadata.get("tokens") or 0),
        "strategy": str(entity.get("strategy") or metadata.get("strategy") or ""),
        "department_id": str(entity.get("department_id") or metadata.get("department_id") or ""),
        "knowledge_base_id": str(
            entity.get("knowledge_base_id") or metadata.get("knowledge_base_id") or ""
        ),
        "knowledge_base_name": str(
            entity.get("knowledge_base_name") or metadata.get("knowledge_base_name") or ""
        ),
        "security_level": str(
            entity.get("security_level") or metadata.get("security_level") or "internal"
        ),
        "acl_roles": list(
            entity.get("acl_roles")
            or metadata.get("acl_roles")
            or ["all"]
        ),
        "file_name": str(entity.get("file_name") or metadata.get("file_name") or ""),
        "created_at": str(entity.get("created_at") or metadata.get("created_at") or ""),
        "permission": metadata.get("permission") or {},
        "metadata": metadata,
        "score": float(hit.get("distance") or 0.0),
    }


def search(
    query_vector: Sequence[float],
    department_id: str,
    top_k: int = 10,
    *,
    knowledge_base_id: str | None = None,
    allowed_clearances: Sequence[str] | None = None,
    roles: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """按部门、密级做向量检索，返回按相似度降序的切片。

    ``roles`` 只用于判断管理员跨部门能力，不再参与文档 ACL 交集；
    文档可见性由部门边界和密级上限决定。
    """
    department = (department_id or "").strip()
    if not department:
        raise VectorStoreError("检索必须提供 department_id")
    vector = [float(value) for value in query_vector]
    if len(vector) != settings.embedding_dim:
        raise VectorStoreError(
            f"查询向量维度 {len(vector)} 与集合维度 {settings.embedding_dim} 不一致"
        )
    limit = max(1, min(int(top_k), 100))
    ensure_collection()
    client = get_milvus_client()
    clearances = [str(item) for item in (allowed_clearances or ["public", "internal"])]
    # 只有主部门（dept_wukong）的管理员可以跨部门；其他部门管理员仍受限。
    parts: list[str] = []
    if not is_super_admin(roles=roles, department_id=department):
        parts.append(f"department_id == {_quote(department)}")
    knowledge_base = (knowledge_base_id or "").strip()
    if knowledge_base:
        parts.append(f"knowledge_base_id == {_quote(knowledge_base)}")
    if clearances:
        levels = ", ".join(_quote(level) for level in clearances)
        parts.append(f"security_level in [{levels}]")
    expr = " and ".join(parts) or "id != ''"
    output_fields = [
        "id",
        "content",
        "doc_id",
        "chunk_index",
        "title",
        "department_id",
        "knowledge_base_id",
        "knowledge_base_name",
        "security_level",
        "acl_roles",
        "file_name",
        "page",
        "tokens",
        "strategy",
        "created_at",
        "metadata",
    ]
    try:
        results = client.search(
            collection_name=settings.milvus_collection,
            data=[vector],
            anns_field="vector",
            search_params={
                "metric_type": settings.milvus_metric_type,
                "params": {},
            },
            limit=limit,
            filter=expr,
            output_fields=output_fields,
        )
    except Exception as exc:  # noqa: BLE001
        raise VectorStoreError(f"Milvus 检索失败：{exc}") from exc

    if not results:
        return []
    return [_hit_to_item(hit) for hit in results[0]]


def delete_by_doc_id(doc_id: str) -> int:
    """删除某个文档的全部切片向量；失败抛 VectorStoreError。"""
    value = (doc_id or "").strip()
    if not value:
        return 0
    ensure_collection()
    try:
        result = get_milvus_client().delete(
            collection_name=settings.milvus_collection,
            filter=f"doc_id == {_quote(value)}",
        )
        return int(result.get("delete_count") or 0) if isinstance(result, dict) else 0
    except Exception as exc:  # noqa: BLE001
        raise VectorStoreError(f"删除 Milvus 文档向量失败：{exc}") from exc


def delete_by_knowledge_base(knowledge_base_id: str) -> int:
    """删除某个知识库的全部切片向量。"""
    value = (knowledge_base_id or "").strip()
    if not value:
        return 0
    ensure_collection()
    try:
        result = get_milvus_client().delete(
            collection_name=settings.milvus_collection,
            filter=f"knowledge_base_id == {_quote(value)}",
        )
        return int(result.get("delete_count") or 0) if isinstance(result, dict) else 0
    except Exception as exc:  # noqa: BLE001
        raise VectorStoreError(f"删除 Milvus 知识库向量失败：{exc}") from exc


def collection_stats() -> dict[str, Any]:
    """集合统计，便于健康检查/排查。"""
    ensure_collection()
    client = get_milvus_client()
    stats = client.get_collection_stats(collection_name=settings.milvus_collection)
    return {
        "collection": settings.milvus_collection,
        "uri": settings.milvus_uri,
        "row_count": int(stats.get("row_count") or 0),
        "dim": settings.embedding_dim,
        "metric_type": settings.milvus_metric_type,
    }


def reset_milvus_client() -> None:
    """测试用：关闭并清空单例。"""
    global _client, _collection_ready
    with _client_lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
        _client = None
        _collection_ready = False
