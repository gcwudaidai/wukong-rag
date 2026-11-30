"""v1 接口依赖：解析当前登录用户。

支持两种令牌传递方式：
1. 标准 `Authorization: Bearer <token>`；
2. 前端 `http.ts` 请求拦截器写入的 `token: <token>` 请求头。
两者同时存在时优先使用 Authorization。

JWT 只用于确认登录身份和 ACL 版本；真正的 roles / clearance /
department_id 从 MongoDB 当前用户记录计算。这样管理员修改权限后，旧
token 会因 acl_version 不匹配被拒绝，刷新令牌可换取新权限。
"""

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.access import derive_identity, validate_claims
from app.core.security import decode_access_claims
from app.datas.mongo import get_users

bearer_scheme = HTTPBearer(auto_error=False)

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="未登录或登录已过期",
        headers=_UNAUTHORIZED_HEADERS,
    )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    #前端
    # 标准 Authorization: Bearer <token>；
    # 前端 http.ts 请求拦截器写入的 token: <token> 请求头。
    if credentials is not None:
        token = credentials.credentials
    else:
        token = request.headers.get("token", "").strip()

    if not token:
        raise _unauthorized()
    #验签
    claims = decode_access_claims(token)
    if claims is None:
        raise _unauthorized()
    # 查字段类型；typ 只允许 access（旧 token 没有 typ 时兼容）
    if not validate_claims(claims):
        raise _unauthorized()
    typ = claims.get("typ")
    if typ is not None and typ != "access":
        raise _unauthorized()

    # 查 Mongo 确认用户还在，并以数据库当前 ACL 为权威
    user_id = claims["sub"]
    user = get_users().find_one({"_id": user_id})
    if user is None:
        raise _unauthorized()

    # 权限变更后 acl_version 会递增，旧 access token 立即失效。
    # 旧 token 没有 ver 时按 1 处理，兼容升级前已登录的用户。
    token_version = claims.get("ver", 1)
    try:
        token_version = int(token_version)
    except (TypeError, ValueError):
        raise _unauthorized() from None
    user_version = int(user.get("acl_version", 1) or 1)
    if token_version != user_version:
        raise _unauthorized()

    # 不使用 claims 里的 roles/clearance：直接读 Mongo 当前值。
    roles, clearance, department_id = derive_identity(user)

    # 只把服务端确认后的身份交给路由和审计中间件；绝不信任请求体部门。
    identity = dict(user)
    identity["roles"] = roles
    identity["clearance"] = clearance
    identity["department_id"] = department_id
    request.state.user = identity
    return identity
