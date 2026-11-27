"""文档详情、切片分页、原文预览、删除与移动接口。"""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.v1.deps import get_current_user
from app.core.access import can_access_knowledge_base, can_access_record
from app.datas.metadata_store import metadata_store
from app.schemas.files import (
    ChunkPageDTO,
    FileContentDTO,
    FileDeleteRequest,
    FileMetaDTO,
    FileMoveRequest,
    KnowledgeBaseDTO,
)
from app.service.documents import (
    DocumentNotFound,
    TargetKnowledgeBaseNotFound,
    delete_document as delete_document_service,
    delete_documents as delete_documents_service,
    get_chunk_page,
    get_file_content,
    get_file_meta,
    move_document as move_document_service,
)

router = APIRouter(prefix="/files", tags=["文档"])


def _raise_not_found(exc: Exception) -> NoReturn:
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


def _can_read(user: dict, doc: dict) -> bool:
    return can_access_record(
        doc,
        roles=user.get("roles"),
        clearance=user.get("clearance"),
        department_id=user.get("department_id"),
    )


def _require_document(user: dict, doc_id: str) -> dict:
    document = metadata_store.get_document(doc_id)
    if document is None or not _can_read(user, document):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")
    return document


@router.get("/{doc_id}", response_model=FileMetaDTO, summary="文档元信息")
def get_document(doc_id: str, user: dict = Depends(get_current_user)) -> FileMetaDTO:
    _require_document(user, doc_id)
    try:
        return get_file_meta(doc_id)
    except DocumentNotFound as exc:
        _raise_not_found(exc)


@router.get("/{doc_id}/chunks", response_model=ChunkPageDTO, summary="文档切片分页")
def list_document_chunks(
    doc_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=6, ge=1, le=100),
    user: dict = Depends(get_current_user),
) -> ChunkPageDTO:
    _require_document(user, doc_id)
    try:
        return get_chunk_page(doc_id, page=page, page_size=page_size)
    except DocumentNotFound as exc:
        _raise_not_found(exc)


@router.get("/{doc_id}/content", response_model=FileContentDTO, summary="文档原文预览")
def get_document_content(
    doc_id: str,
    user: dict = Depends(get_current_user),
) -> FileContentDTO:
    _require_document(user, doc_id)
    try:
        return get_file_content(doc_id)
    except DocumentNotFound as exc:
        _raise_not_found(exc)


@router.post("/delete", summary="批量删除文档")
def delete_documents(
    payload: FileDeleteRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, list[str]]:
    for doc_id in payload.ids:
        _require_document(user, doc_id)
    return {"deleted": delete_documents_service(payload.ids)}


@router.delete(
    "/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除单个文档",
)
def delete_document(
    doc_id: str,
    user: dict = Depends(get_current_user),
) -> Response:
    _require_document(user, doc_id)
    try:
        delete_document_service(doc_id)
    except DocumentNotFound as exc:
        _raise_not_found(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{doc_id}/move",
    response_model=KnowledgeBaseDTO,
    summary="移动文档到其他知识库",
)
def move_document(
    doc_id: str,
    payload: FileMoveRequest,
    user: dict = Depends(get_current_user),
) -> KnowledgeBaseDTO:
    _require_document(user, doc_id)
    target = metadata_store.get_knowledge_base(payload.folder_id)
    if target is None or not can_access_knowledge_base(
        target,
        roles=user.get("roles"),
        department_id=user.get("department_id"),
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="目标知识库不存在",
        )
    try:
        return move_document_service(doc_id, payload.folder_id)
    except (DocumentNotFound, TargetKnowledgeBaseNotFound) as exc:
        _raise_not_found(exc)
