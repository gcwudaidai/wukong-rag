"""文档业务：元信息、切片分页、原文预览、删除与移动。"""

from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from app.core.config import settings
from app.datas.metadata_store import metadata_store
from app.datas.object_store import get_object_store
from app.schemas.files import (
    ChunkItemDTO,
    ChunkPageDTO,
    FileContentDTO,
    FileMetaDTO,
    KnowledgeBaseDTO,
)
from app.service.ingestion.parser import parse_document

logger = logging.getLogger(__name__)

_CONTENT_PREVIEW_LIMIT = 200_000


class DocumentServiceError(RuntimeError):
    """文档业务可预期的错误。"""


class DocumentNotFound(DocumentServiceError):
    """文档不存在。"""


class TargetKnowledgeBaseNotFound(DocumentServiceError):
    """移动目标知识库不存在。"""


def get_document_or_raise(doc_id: str) -> dict[str, Any]:
    document = metadata_store.get_document(doc_id)
    if document is None:
        raise DocumentNotFound("文档不存在")
    return document


def _folder_name(document: dict[str, Any]) -> str:
    knowledge_base_id = document.get("knowledge_base_id")
    if knowledge_base_id:
        knowledge_base = metadata_store.get_knowledge_base(str(knowledge_base_id))
        if knowledge_base is not None:
            return str(knowledge_base.get("name") or knowledge_base_id)
    return str(knowledge_base_id or "")


def _to_file_meta(document: dict[str, Any]) -> FileMetaDTO:
    return FileMetaDTO(
        id=str(document.get("id")),
        folderId=str(document.get("knowledge_base_id") or ""),
        name=str(document.get("name") or ""),
        ext=str(document.get("ext") or ""),
        size=int(document.get("size") or 0),
        chunks=int(document.get("chunks") or 0),
        updatedAt=str(document.get("updated_at") or document.get("uploaded_at") or ""),
        folderName=_folder_name(document),
        status=str(document.get("status") or "success"),
        uploadedAt=str(document.get("uploaded_at") or ""),
        pages=max(1, int(document.get("pages") or 1)),
        tokens=max(0, int(document.get("tokens") or 0)),
        hash=str(document.get("hash") or ""),
    )


def get_file_meta(doc_id: str) -> FileMetaDTO:
    return _to_file_meta(get_document_or_raise(doc_id))


def get_chunk_page(doc_id: str, *, page: int, page_size: int) -> ChunkPageDTO:
    get_document_or_raise(doc_id)
    all_chunks = metadata_store.get_chunks(doc_id)
    start = (page - 1) * page_size
    items = [
        ChunkItemDTO(
            index=max(1, int(item.get("index") or 1)),
            title=(str(item["title"]) if item.get("title") else None),
            content=str(item.get("content") or ""),
            tokens=max(0, int(item.get("tokens") or 0)),
            page=max(1, int(item.get("page") or 1)),
        )
        for item in all_chunks[start : start + page_size]
    ]
    return ChunkPageDTO(
        total=len(all_chunks),
        page=page,
        pageSize=page_size,
        items=items,
    )


def _chunks_text(doc_id: str) -> str:
    parts: list[str] = []
    for chunk in metadata_store.get_chunks(doc_id):
        title = chunk.get("title")
        content = str(chunk.get("content") or "").strip()
        if not content:
            continue
        parts.append(f"【{title}】\n{content}" if title else content)
    return "\n\n".join(parts)


def _parse_object_text(object_key: str, ext: str) -> str:
    """对象存储可能是 MinIO，没有本地路径；先取字节再落临时文件解析。"""

    data = get_object_store().read_bytes(object_key)
    if not data:
        return ""

    suffix = f".{ext}" if ext else ".bin"
    tmp_path: Path | None = None
    try:
        with NamedTemporaryFile(prefix="wukong-preview-", suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        return parse_document(tmp_path, ext).text
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def get_file_content(doc_id: str) -> FileContentDTO:
    document = get_document_or_raise(doc_id)
    ext = str(document.get("ext") or "").lower()
    text = ""

    object_key = document.get("object_key")
    if object_key:
        try:
            text = _parse_object_text(str(object_key), ext)
        except Exception as exc:  # noqa: BLE001 - 预览失败时回退到切片正文
            logger.warning("解析原文失败，回退到切片正文：%s", exc)

    if not text.strip():
        text = _chunks_text(doc_id)

    if not text.strip():
        return FileContentDTO(type="unsupported", content="", truncated=False)

    truncated = len(text) > _CONTENT_PREVIEW_LIMIT
    return FileContentDTO(
        type="markdown" if ext == "md" else "text",
        content=text[:_CONTENT_PREVIEW_LIMIT],
        truncated=truncated,
    )


def delete_documents(ids: list[str]) -> list[str]:
    deleted: list[str] = []
    for doc_id in dict.fromkeys(ids):
        document = metadata_store.get_document(doc_id)
        if document is None:
            continue
        object_key = document.get("object_key")
        if object_key:
            try:
                get_object_store().delete(str(object_key))
            except Exception as exc:  # noqa: BLE001
                logger.warning("清理文档对象失败：%s", exc)
        if metadata_store.delete_document(doc_id):
            deleted.append(doc_id)
            if settings.vector_index_enabled:
                from app.service.indexer import remove_document_vectors

                remove_document_vectors(doc_id)
    return deleted


def delete_document(doc_id: str) -> None:
    document = get_document_or_raise(doc_id)
    object_key = document.get("object_key")
    if object_key:
        try:
            get_object_store().delete(str(object_key))
        except Exception as exc:  # noqa: BLE001
            logger.warning("清理文档对象失败：%s", exc)
    metadata_store.delete_document(doc_id)
    if settings.vector_index_enabled:
        from app.service.indexer import remove_document_vectors

        remove_document_vectors(doc_id)


def move_document(doc_id: str, folder_id: str) -> KnowledgeBaseDTO:
    get_document_or_raise(doc_id)
    result = metadata_store.move_document(doc_id, folder_id)
    if result is None:
        raise TargetKnowledgeBaseNotFound("目标知识库不存在")
    _, target = result
    if settings.vector_index_enabled:
        try:
            from app.service.indexer import reindex_document

            reindex_document(doc_id)
        except Exception as exc:  # noqa: BLE001 - 元数据已移动，向量重建失败只记录
            logger.warning("移动后重建向量失败（doc_id=%s）：%s", doc_id, exc)
    return KnowledgeBaseDTO(
        id=str(target.get("id")),
        name=str(target.get("name")),
        description=str(target.get("description") or ""),
        department_id=target.get("department_id"),
        doc_count=max(0, int(target.get("doc_count") or 0)),
        size=max(0, int(target.get("size") or 0)),
        created_at=str(target.get("created_at") or ""),
        updated_at=str(target.get("updated_at") or ""),
    )
