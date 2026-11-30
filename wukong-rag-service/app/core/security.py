"""密码哈希与 JWT 令牌工具。"""

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings

PBKDF2_ITERATIONS = 260_000
_HASH_ALGORITHM = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    """使用 PBKDF2-HMAC-SHA256 加盐哈希密码。"""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "$".join(
        [
            _HASH_ALGORITHM,
            str(PBKDF2_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码与数据库中的哈希是否匹配。"""
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$", 3)
        if algorithm != _HASH_ALGORITHM:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

#**JWT**：是一整个令牌（字符串），用来做登录鉴权
def create_access_token(
    user_id: str,
    *,
    dept_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
    acl_version: int = 1,
) -> str:
    """签发访问 JWT。

    claims 只承担身份提示与 ACL 版本校验；真正的权限由鉴权层读取
    MongoDB 当前用户后计算。``acl_version`` 用于让权限变更后的旧 token
    立即失效。
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,  # 令牌属于谁（用户 ID）
        "dept_id": dept_id,  # 部门 ID（数据权限边界）
        "roles": list(roles or []),  # 角色列表（签发时的快照）
        "clearance": clearance,  # 密级（签发时的快照）
        "ver": int(acl_version),  # 用户 ACL 版本
        "typ": "access",  # 防止刷新令牌等其它令牌被当作 access token
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)

#**claims**：是 JWT 里面装的 “内容 / 数据字段”
def decode_access_claims(token: str) -> dict | None:
    """校验 JWT 并返回完整 claims；无效、过期或缺 sub 返回 None。"""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    return payload


def decode_access_token(token: str) -> str | None:
    """兼容旧调用：只返回用户 ID（审计日志仍在使用）。"""
    claims = decode_access_claims(token)
    return str(claims["sub"]) if claims else None
