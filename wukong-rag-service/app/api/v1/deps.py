"""v1 接口依赖：解析当前登录用户。

支持两种令牌传递方式：
1. 标准 `Authorization: Bearer <token>`；
2. 前端 `http.ts` 请求拦截器写入的 `token: <token>` 请求头。
两者同时存在时优先使用 Authorization。

JWT claims（dept_id / roles / clearance）是权限的唯一权威来源；请求体、
query 参数和 localStorage 都不得覆盖它。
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
    if credentials is not None:
        token = credentials.credentials
    else:
        token = request.headers.get("token", "").strip()

    if not token:
        raise _unauthorized()

    claims = decode_access_claims(token)
    if claims is None:
        raise _unauthorized()
    if not validate_claims(claims):
        raise _unauthorized()

    user_id = claims["sub"]
    user = get_users().find_one({"_id": user_id})
    if user is None:
        raise _unauthorized()

    roles, clearance, department_id = derive_identity(user, claims)

    # 只把服务端确认后的身份交给路由和审计中间件；绝不信任请求体部门。
    identity = dict(user)
    identity["roles"] = roles
    identity["clearance"] = clearance
    identity["department_id"] = department_id
    request.state.user = identity
    return identity
