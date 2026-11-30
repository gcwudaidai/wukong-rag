"""v1 认证接口：注册、登录、当前用户、退出登录。"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.api.v1.deps import get_current_user
from app.core.access import (
    clearance_label,
    derive_identity,
    is_valid_clearance,
    normalize_roles,
    normalize_user_clearance,
    role_label,
)
from app.core.config import settings
from app.core.departments import resolve_department_name
from app.core.security import create_access_token, hash_password, verify_password
from app.datas.mongo import get_users
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.service.audit import record_acl_event
from app.service.refresh_tokens import (
    consume_refresh_token,
    issue_refresh_token,
    revoke_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["认证"])
logger = logging.getLogger(__name__)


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
    """补齐旧用户 ACL 默认值；非法/缺失密级回落 public 并审计。"""
    roles = normalize_roles(
        user.get("roles"),
        role=user.get("role"),
        department_id=user.get("department_id"),
    )
    raw_clearance = user.get("clearance")
    clearance = normalize_user_clearance(raw_clearance)
    display_role = role_label(roles)
    display_clearance = clearance_label(clearance)
    acl_version = int(user.get("acl_version", 1) or 1)
    acl_changed = (
        roles != list(user.get("roles") or [])
        or clearance != user.get("clearance")
    )

    updates: dict[str, object] = {}
    if roles != list(user.get("roles") or []):
        updates["roles"] = roles
    if clearance != user.get("clearance"):
        updates["clearance"] = clearance
    if display_role != user.get("role"):
        updates["role"] = display_role
    if display_clearance != user.get("clearance_name"):
        updates["clearance_name"] = display_clearance
    if acl_changed:
        acl_version += 1
        updates["acl_version"] = acl_version
    elif "acl_version" not in user:
        # 旧用户首次登录时补默认版本，不需要因此让旧 token 失效。
        updates["acl_version"] = acl_version

    if updates:
        get_users().update_one({"_id": user["_id"]}, {"$set": updates})
    if not is_valid_clearance(raw_clearance):
        try:
            record_acl_event(
                user=user,
                action="auth.clearance_invalid",
                detail={
                    "original_clearance": None if raw_clearance is None else str(raw_clearance)[:64],
                    "normalized_clearance": clearance,
                    "missing": raw_clearance is None or not str(raw_clearance).strip(),
                },
            )
        except Exception:
            logger.exception("记录非法用户密级审计失败 user=%s", user.get("_id"))
    enriched = dict(user)
    enriched.update(updates)
    enriched["roles"] = roles
    enriched["clearance"] = clearance
    enriched["acl_version"] = acl_version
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
        acl_version=int(user.get("acl_version", 1) or 1),
    )


def _token_response(user: dict) -> TokenResponse:
    """签发访问令牌 + 刷新令牌。"""
    refresh_token, refresh_expires_in = issue_refresh_token(str(user["_id"]))
    return TokenResponse(
        token=_issue_token(user),
        refresh_token=refresh_token,
        expires_in=int(settings.access_token_expire_minutes) * 60,
        refresh_expires_in=refresh_expires_in,
        user=_to_user_out(user),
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
    document["acl_version"] = 1
    document["role"] = role_label(document["roles"])
    document["clearance_name"] = clearance_label(document["clearance"])

    try:
        get_users().insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="账号已存在，请直接登录",
        ) from None
    return _token_response(document)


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
    return _token_response(user)


@router.post("/refresh", response_model=TokenResponse, summary="刷新访问令牌")
def refresh(payload: RefreshRequest) -> TokenResponse:
    """用刷新令牌换取新的 access/refresh 令牌。

    旧刷新令牌在本次调用中立即失效（轮换）；用户权限从 MongoDB 重新读取，
    因此管理员修改角色/密级后，刷新即可拿到新权限，但旧 access token 已
    因 acl_version 变化而失效。
    """
    record = consume_refresh_token(payload.refresh_token)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="刷新令牌无效、已过期或已轮换",
        )

    user = get_users().find_one({"_id": record["user_id"]})
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )
    user = _ensure_user_acl(user)
    return _token_response(user)


@router.get("/me", response_model=UserOut, summary="当前登录用户")
def me(current_user: dict = Depends(get_current_user)) -> UserOut:
    """携带 `Authorization: Bearer <token>` 或 `token` 请求头获取当前用户信息。"""
    return _to_user_out(current_user)


@router.post("/logout", summary="退出登录")
def logout(payload: RefreshRequest | None = None) -> dict[str, bool]:
    """撤销刷新令牌；access token 仍按自身过期时间失效。

    前端退出时应同时传 ``refresh_token``。为了兼容旧前端，未传时也返回成功，
    仅由客户端清理本地 access token。
    """
    if payload is not None:
        revoke_refresh_token(payload.refresh_token)
    return {"ok": True}
