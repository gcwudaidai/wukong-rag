"""v1 认证接口：注册、登录、当前用户、退出登录。"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.api.v1.deps import get_current_user
from app.core.access import (
    clearance_label,
    derive_identity,
    normalize_clearance,
    normalize_roles,
    role_label,
)
from app.core.departments import resolve_department_name
from app.core.security import create_access_token, hash_password, verify_password
from app.datas.mongo import get_users
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["认证"])


def _to_user_out(user: dict) -> UserOut:
    roles, clearance, _department = derive_identity(user)
    return UserOut(
        id=str(user["_id"]),
        username=user["username"],
        displayName=user["display_name"],
        role=role_label(roles),
        departmentId=user.get("department_id"),
        departmentName=user.get("department_name"),
        roles=roles,
        clearance=clearance,
        clearanceName=clearance_label(clearance),
    )


def _ensure_user_acl(user: dict) -> dict:
    """Persist ACL defaults for legacy users."""
    roles = normalize_roles(
        user.get("roles"),
        role=user.get("role"),
        department_id=user.get("department_id"),
    )
    clearance = normalize_clearance(
        user.get("clearance"),
        roles=roles,
        role=user.get("role"),
    )
    display_role = role_label(roles)
    display_clearance = clearance_label(clearance)
    updates: dict[str, object] = {}
    if roles != list(user.get("roles") or []):
        updates["roles"] = roles
    if clearance != user.get("clearance"):
        updates["clearance"] = clearance
    if display_role != user.get("role"):
        updates["role"] = display_role
    if display_clearance != user.get("clearance_name"):
        updates["clearance_name"] = display_clearance
    if updates:
        get_users().update_one({"_id": user["_id"]}, {"$set": updates})
    enriched = dict(user)
    enriched.update(updates)
    enriched["roles"] = roles
    enriched["clearance"] = clearance
    enriched.setdefault("role", display_role)
    enriched.setdefault("clearance_name", display_clearance)
    return enriched


def _issue_token(user: dict) -> str:
    roles, clearance, department_id = derive_identity(user)
    return create_access_token(
        str(user["_id"]),
        dept_id=department_id,
        roles=roles,
        clearance=clearance,
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="注册",
)
def register(payload: RegisterRequest) -> TokenResponse:
    """用户名 + 密码注册，成功后直接返回带身份 claims 的登录令牌。"""
    # 自助注册不能进入特权部门（dept_legal 会自动获得 legal/regulation）。
    if payload.department_id == "dept_legal":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="法务部门账号需由管理员创建",
        )
    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    display_name = (payload.display_name or "").strip() or payload.username

    document = {
        "_id": user_id,
        "username": payload.username,
        "username_lower": payload.username.lower(),
        "password_hash": hash_password(payload.password),
        "display_name": display_name,
        "role": "普通用户",
        "department_id": payload.department_id,
        "department_name": resolve_department_name(payload.department_id),
        "created_at": now,
    }
    document["roles"] = normalize_roles(
        None,
        role=document["role"],
        department_id=document["department_id"],
    )
    # 新注册账号从最低可见范围开始：普通用户 + public。
    # 需要更高密级时由管理员在 /admin/users 或 MongoDB 中调整。
    document["clearance"] = "public"
    document["role"] = role_label(document["roles"])
    document["clearance_name"] = clearance_label(document["clearance"])

    try:
        get_users().insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="账号已存在，请直接登录",
        ) from None
    return TokenResponse(token=_issue_token(document), user=_to_user_out(document))


@router.post("/login", response_model=TokenResponse, summary="登录")
def login(payload: LoginRequest) -> TokenResponse:
    """用户名 + 密码登录，成功返回带身份 claims 的 JWT。"""
    user = get_users().find_one({"username_lower": payload.username.lower()})

    if user is None or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    user = _ensure_user_acl(user)
    return TokenResponse(token=_issue_token(user), user=_to_user_out(user))


@router.get("/me", response_model=UserOut, summary="当前登录用户")
def me(current_user: dict = Depends(get_current_user)) -> UserOut:
    """携带 `Authorization: Bearer <token>` 或 `token` 请求头获取当前用户信息。"""
    return _to_user_out(current_user)


@router.post("/logout", summary="退出登录")
def logout() -> dict[str, bool]:
    """无状态 JWT 退出：服务端不保存会话，由前端清除本地令牌。"""
    return {"ok": True}
