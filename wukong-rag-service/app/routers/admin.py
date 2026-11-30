"""管理员用户管理：角色/密级/部门的下拉编辑与写回 MongoDB。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.deps import get_current_user
from app.core.access import (
    ROLE_LABELS,
    access_meta,
    clearance_label,
    derive_identity,
    is_super_admin,
    normalize_clearance,
    normalize_roles,
    role_label,
)
from app.core.departments import DEPARTMENT_NAMES, resolve_department_name
from app.datas.mongo import get_users
from app.schemas.admin import (
    AccessMeta,
    AccessOption,
    AdminUserOut,
    AdminUserPage,
    AdminUserUpdate,
)

router = APIRouter(prefix="/admin", tags=["管理员"])


def _require_admin(user: dict = Depends(get_current_user)) -> dict:
    # 以 MongoDB 最新角色为准：管理员把某人降级后，对方即使还持有旧 JWT
    # 也不能继续调用管理员接口（旧 token 的数据 ACL 仍按签发时身份计算）。
    fresh = get_users().find_one({"_id": user["_id"]})
    if fresh is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )
    roles, clearance, department_id = derive_identity(fresh)
    if "admin" not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    # 部门/密级同样以数据库最新记录为准，避免旧 token 让被调岗的管理员
    # 继续带着原部门身份操作。
    return {
        **user,
        "roles": roles,
        "clearance": clearance,
        "department_id": department_id,
    }


def _is_super(admin: dict) -> bool:
    return is_super_admin(
        roles=admin.get("roles"),
        department_id=admin.get("department_id"),
    )


def _to_admin_user(user: dict) -> AdminUserOut:
    roles, clearance, department_id = derive_identity(user)
    return AdminUserOut(
        id=str(user["_id"]),
        username=user["username"],
        displayName=user.get("display_name") or user["username"],
        role=role_label(roles),
        roles=roles,
        departmentId=department_id,
        departmentName=resolve_department_name(department_id),
        clearance=clearance,
        clearanceName=clearance_label(clearance),
        createdAt=user.get("created_at"),
    )


@router.get(
    "/users",
    response_model=AdminUserPage,
    summary="用户列表（管理员）",
)
def list_users(
    keyword: str | None = Query(default=None, max_length=50),
    admin: dict = Depends(_require_admin),
) -> AdminUserPage:
    query: dict = {}
    if not _is_super(admin):
        query["department_id"] = admin.get("department_id")
    if keyword and keyword.strip():
        text = keyword.strip()
        keyword_query = {
            "$or": [
                {"username": {"$regex": text, "$options": "i"}},
                {"display_name": {"$regex": text, "$options": "i"}},
            ]
        }
        query = {"$and": [query, keyword_query]} if query else keyword_query
    docs = list(get_users().find(query).sort("created_at", 1))
    return AdminUserPage(items=[_to_admin_user(item) for item in docs], total=len(docs))


@router.get(
    "/access-meta",
    response_model=AccessMeta,
    summary="角色/密级/部门下拉选项（管理员）",
)
def get_access_meta(admin: dict = Depends(_require_admin)) -> AccessMeta:
    meta = access_meta()
    if _is_super(admin):
        departments = [
            AccessOption(id=dept_id, name=name)
            for dept_id, name in DEPARTMENT_NAMES.items()
        ]
    else:
        department_id = str(admin.get("department_id") or "")
        departments = [
            AccessOption(
                id=department_id,
                name=DEPARTMENT_NAMES.get(department_id, department_id),
            )
        ]
    return AccessMeta(
        roles=[AccessOption(**item) for item in meta["roles"]],
        clearances=[AccessOption(**item) for item in meta["clearances"]],
        departments=departments,
    )


@router.patch(
    "/users/{user_id}",
    response_model=AdminUserOut,
    summary="修改用户角色/密级/部门（管理员）",
)
def update_user(
    user_id: str,
    payload: AdminUserUpdate,
    admin: dict = Depends(_require_admin),
) -> AdminUserOut:
    target = get_users().find_one({"_id": user_id})
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    current_roles, current_clearance, current_department = derive_identity(target)
    if not _is_super(admin) and current_department != admin.get("department_id"):
        # 对外不暴露其他部门用户是否存在。
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    department_id = payload.department_id or current_department
    if not _is_super(admin) and department_id != admin.get("department_id"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="部门管理员只能管理本部门用户",
        )
    if department_id and department_id not in DEPARTMENT_NAMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="部门不存在",
        )

    roles = (
        normalize_roles(payload.roles, department_id=department_id)
        if payload.roles is not None
        else current_roles
    )
    if "admin" in current_roles and "admin" not in roles:
        admin_count = get_users().count_documents({"roles": "admin"})
        if admin_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="至少保留一个管理员",
            )

    clearance = (
        normalize_clearance(payload.clearance, roles=roles)
        if payload.clearance is not None
        else current_clearance
    )
    update = {
        "roles": roles,
        "role": role_label(roles),
        "clearance": clearance,
        "clearance_name": clearance_label(clearance),
        "department_id": department_id,
        "department_name": resolve_department_name(department_id),
    }
    acl_changed = (
        roles != current_roles
        or clearance != current_clearance
        or department_id != current_department
    )
    if acl_changed:
        # 让该用户已签发的 access token 在下次请求时失效；
        # 刷新令牌仍然有效，可换取带新权限的 access token。
        update["acl_version"] = int(target.get("acl_version", 1) or 1) + 1
    get_users().update_one({"_id": target["_id"]}, {"$set": update})
    return _to_admin_user({**target, **update})


@router.get(
    "/access-options",
    include_in_schema=False,
    summary="兼容旧下拉选项路径",
)
def access_options_legacy(_admin: dict = Depends(_require_admin)) -> dict:
    meta = access_meta()
    return {
        "roles": [{"id": role, "name": name} for role, name in ROLE_LABELS.items()],
        "clearances": meta["clearances"],
    }
