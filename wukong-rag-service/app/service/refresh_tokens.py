"""刷新令牌服务。

刷新令牌是随机不透明字符串，服务端只保存 SHA-256 哈希。刷新时原子地
把旧令牌标记为已轮换，再签发新的一对 access/refresh token。
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument

from app.core.config import settings
from app.datas.mongo import get_refresh_tokens

_REFRESH_TOKEN_BYTES = 48


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_refresh_token(raw_token: str) -> str:
    """返回刷新令牌的 SHA-256 摘要，用于数据库查询。"""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def issue_refresh_token(user_id: str) -> tuple[str, int]:
    """为指定用户签发刷新令牌。

    返回 ``(明文令牌, 有效秒数)``；明文只返回给客户端，数据库只存哈希。
    """
    raw_token = secrets.token_urlsafe(_REFRESH_TOKEN_BYTES)
    days = max(1, int(settings.refresh_token_expire_days))
    now = _now()
    expires_at = now + timedelta(days=days)
    get_refresh_tokens().insert_one(
        {
            "_id": hash_refresh_token(raw_token),
            "user_id": str(user_id),
            "created_at": now,
            "expires_at": expires_at,
            "revoked_at": None,
        }
    )
    return raw_token, days * 24 * 60 * 60


def consume_refresh_token(raw_token: str) -> dict | None:
    """原子消费刷新令牌；无效、过期或已轮换时返回 None。"""
    token = (raw_token or "").strip()
    if not token:
        return None
    now = _now()
    return get_refresh_tokens().find_one_and_update(
        {
            "_id": hash_refresh_token(token),
            "revoked_at": None,
            "expires_at": {"$gt": now},
        },
        {"$set": {"revoked_at": now, "last_used_at": now}},
        return_document=ReturnDocument.BEFORE,
    )


def revoke_refresh_token(raw_token: str) -> None:
    """撤销单个刷新令牌；不存在或已撤销时静默返回。"""
    token = (raw_token or "").strip()
    if not token:
        return
    get_refresh_tokens().update_one(
        {"_id": hash_refresh_token(token), "revoked_at": None},
        {"$set": {"revoked_at": _now()}},
    )


def revoke_user_refresh_tokens(user_id: str) -> None:
    """撤销用户全部刷新令牌（改密、禁用账号等场景使用）。"""
    get_refresh_tokens().update_many(
        {"user_id": str(user_id), "revoked_at": None},
        {"$set": {"revoked_at": _now()}},
    )
