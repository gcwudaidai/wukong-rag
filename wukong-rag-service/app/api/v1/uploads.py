"""文档上传接口：只负责 HTTP 参数与错误映射。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.v1.deps import get_current_user
from app.core.access import (
    can_access_knowledge_base,
    is_super_admin,
    normalize_security_level,
)
from app.datas.metadata_store import metadata_store
from app.schemas.files import BatchUploadResponse
from app.service.ingestion import (
    DepartmentRequired,
    KnowledgeBaseNotFound,
    process_upload_batch,
)

router = APIRouter(tags=["上传"])

# 前端可选的密级（由上传者显式指定；不传时仍按服务端规则自动判定）
ALLOWED_SECURITY_LEVELS = ("public", "internal", "confidential", "regulation")


@router.post(
    "/upload",
    response_model=BatchUploadResponse,
    summary="批量上传、解析并切片",
    operation_id="upload_documents",
)
async def upload_documents(
    files: list[UploadFile] = File(..., description="一个或多个文件"),
    department_id: str | None = Form(default=None, description="权限部门 ID"),
    knowledge_base: str | None = Form(default=None, description="目标知识库 ID"),
    knowledge_base_name: str | None = Form(default=None, description="兼容前端旧参数"),
    security_level: str | None = Form(default=None, description="密级：public/internal/confidential/regulation"),
    user: dict = Depends(get_current_user),
) -> BatchUploadResponse:
    """前端真实模式使用：POST /api/upload；部门和权限来自登录身份。"""
    del knowledge_base_name
    # 显式密级：不传则保持服务端自动判定；传了就必须是 4 档之一。
    explicit_level: str | None = None
    if security_level is not None and str(security_level).strip():
        candidate = normalize_security_level(security_level, default="")
        if candidate not in ALLOWED_SECURITY_LEVELS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"密级不合法：{security_level}，可选 {' / '.join(ALLOWED_SECURITY_LEVELS)}",
            )
        explicit_level = candidate
    target = None
    if knowledge_base:
        target = metadata_store.get_knowledge_base(knowledge_base)
        if target is None or not can_access_knowledge_base(
            target,
            roles=user.get("roles"),
            department_id=user.get("department_id"),
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="知识库不存在",
            )
    requested_department = (department_id or "").strip()
    # 表单部门不再可信：有知识库时用知识库部门，否则用 JWT 身份部门。
    effective_department = (
        str(target.get("department_id") or "") if target else str(user.get("department_id") or "")
    )

    # 机密文档必须显式选择归属部门，且不能与目标知识库/当前部门冲突。
    # 其他密级仍由知识库部门（或 JWT 部门）决定，避免跨部门挂载文档。
    if explicit_level == "confidential":
        if not requested_department:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="机密文档必须选择归属部门",
            )
        if target is not None:
            target_department = str(target.get("department_id") or "").strip()
            if target_department and requested_department != target_department:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="机密文档的归属部门必须与目标知识库一致",
                )
            effective_department = target_department or requested_department
        elif is_super_admin(
            roles=user.get("roles"),
            department_id=user.get("department_id"),
        ):
            effective_department = requested_department
        elif requested_department != effective_department:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="不能向其他部门上传",
            )

    if not is_super_admin(
        roles=user.get("roles"),
        department_id=user.get("department_id"),
    ) and requested_department and requested_department != effective_department:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="不能向其他部门上传",
        )
    try:
        return await process_upload_batch(
            files,
            department_id=effective_department,
            knowledge_base=knowledge_base,
            security_level=explicit_level,
        )
    except KnowledgeBaseNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except DepartmentRequired as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
