"""知识库 CRUD 与文档列表接口。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.v1.deps import get_current_user
from app.core.access import (
    can_access_knowledge_base,
    can_access_record,
    is_super_admin,
)
from app.core.departments import DEPARTMENT_NAMES
from app.datas.metadata_store import metadata_store
from app.datas.object_store import get_object_store
from app.schemas.files import (
    KnowledgeBaseCreate,
    KnowledgeBaseDTO,
    KnowledgeBaseUpdate,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/knowledge-bases", tags=["知识库"])


def _knowledge_base_dto(item: dict[str, Any]) -> KnowledgeBaseDTO:
    return KnowledgeBaseDTO(**item)


def _visible_kb(user: dict, knowledge_base_id: str) -> dict[str, Any]:
    item = metadata_store.get_knowledge_base(knowledge_base_id)
    if item is None or not can_access_knowledge_base(
        item,
        roles=user.get("roles"),
        department_id=user.get("department_id"),
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="知识库不存在",
        )
    return item


@router.get("", response_model=list[KnowledgeBaseDTO], summary="知识库列表")
def list_knowledge_bases(
    user: dict = Depends(get_current_user),
) -> list[KnowledgeBaseDTO]:
    """上传页与资料页共用的知识库列表，按当前身份可见范围过滤。"""
    items = [
        item
        for item in metadata_store.list_knowledge_bases()
        if can_access_knowledge_base(
            item,
            roles=user.get("roles"),
            department_id=user.get("department_id"),
        )
    ]
    return [_knowledge_base_dto(item) for item in items]


@router.post(
    "",
    response_model=KnowledgeBaseDTO,
    status_code=status.HTTP_201_CREATED,
    summary="新建知识库",
)
def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    user: dict = Depends(get_current_user),
) -> KnowledgeBaseDTO:
    """新建知识库；名称重复返回 409，部门不存在/越权返回 422。"""
    department_id = payload.department_id.strip()
    if not department_id:
        department_id = (
            "dept_wukong"
            if is_super_admin(
                roles=user.get("roles"),
                department_id=user.get("department_id"),
            )
            else str(user.get("department_id") or "")
        )
    if department_id not in DEPARTMENT_NAMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="部门不存在",
        )
    if not is_super_admin(
        roles=user.get("roles"),
        department_id=user.get("department_id"),
    ) and department_id != str(user.get("department_id") or ""):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="不能为其他部门创建知识库",
        )
    try:
        knowledge_base = metadata_store.create_knowledge_base(
            payload.name,
            payload.description,
            department_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return _knowledge_base_dto(knowledge_base)


@router.patch(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseDTO,
    summary="修改知识库",
)
def update_knowledge_base(
    knowledge_base_id: str,
    payload: KnowledgeBaseUpdate,
    user: dict = Depends(get_current_user),
) -> KnowledgeBaseDTO:
    """修改知识库名称/说明；不存在/越权返回 404，重名返回 409。"""
    _visible_kb(user, knowledge_base_id)
    try:
        knowledge_base = metadata_store.update_knowledge_base(
            knowledge_base_id,
            name=payload.name,
            description=payload.description,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if knowledge_base is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="知识库不存在",
        )
    return _knowledge_base_dto(knowledge_base)


@router.delete(
    "/{knowledge_base_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="删除知识库",
)
def delete_knowledge_base(
    knowledge_base_id: str,
    user: dict = Depends(get_current_user),
) -> None:
    """删除知识库，级联删除其文档/切片，并清理已上传的原始文件。"""
    _visible_kb(user, knowledge_base_id)
    removed_documents = metadata_store.delete_knowledge_base(knowledge_base_id)
    if removed_documents is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="知识库不存在",
        )

    store = get_object_store()
    for document in removed_documents:
        object_key = document.get("object_key")
        if not object_key:
            continue
        try:
            store.delete(str(object_key))
        except Exception:  # noqa: BLE001 - 文件已不存在时不影响元数据删除
            logger.warning("清理知识库文件失败：%s", object_key)

    try:
        from app.service.indexer import remove_knowledge_base_vectors

        remove_knowledge_base_vectors(knowledge_base_id)
    except Exception:  # noqa: BLE001 - 向量库不可用不应阻塞删除
        logger.warning("清理知识库向量失败：%s", knowledge_base_id)


@router.get(
    "/{knowledge_base_id}/documents",
    summary="知识库文档列表",
)
def list_knowledge_base_documents(
    knowledge_base_id: str,
    user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """返回某个知识库下当前身份可见的文档；不存在/越权返回 404。"""
    _visible_kb(user, knowledge_base_id)
    return [
        doc
        for doc in metadata_store.list_documents(knowledge_base_id=knowledge_base_id)
        if can_access_record(
            doc,
            roles=user.get("roles"),
            clearance=user.get("clearance"),
            department_id=user.get("department_id"),
        )
    ]
