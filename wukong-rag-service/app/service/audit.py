"""审计日志：记录通过鉴权的 HTTP 请求，并提供分页筛选与聚合统计。"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from starlette.requests import Request

from app.core.security import decode_access_token
from app.datas.mongo import get_audit_logs, get_users

LOCAL_TZ = ZoneInfo("Asia/Shanghai")
_UTC = timezone.utc


def resolve_request_user(request: Request) -> dict[str, Any] | None:
    """解析请求携带的合法 token；端点自身未声明鉴权依赖时也能识别登录用户。"""
    user = getattr(request.state, "user", None)
    if user:
        return user
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    else:
        token = request.headers.get("token", "").strip()
    if not token:
        return None
    user_id = decode_access_token(token)
    if not user_id:
        return None
    return get_users().find_one({"_id": user_id})


def record_request(
    *,
    user: dict[str, Any],
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    ip: str,
    created_at: datetime,
    trace_id: str | None = None,
) -> None:
    """写入一条审计日志；由后台任务调用，失败不影响业务响应。"""
    username = str(user.get("username") or user.get("_id") or "unknown")
    document = {
        "action": f"http.{method.lower()}",
        "actor": username,
        "actor_id": str(user.get("_id") or ""),
        "status": int(status_code),
        "method": method.upper(),
        "path": path,
        "duration_ms": round(float(duration_ms), 2),
        "ip": ip,
        "created_at": created_at,
        "trace_id": trace_id or "",
    }
    get_audit_logs().insert_one(document)


def record_acl_event(
    *,
    user: dict[str, Any],
    action: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """写入 ACL 安全事件，供审计页筛选异常账号。

    与 HTTP 审计共用 ``audit_logs`` 集合；``action`` 使用 ``auth.*``，
    前端可通过操作筛选查看。记录失败不应阻断登录，调用方负责兜底。
    """
    username = str(user.get("username") or user.get("_id") or "unknown")
    document: dict[str, Any] = {
        "action": action,
        "actor": username,
        "actor_id": str(user.get("_id") or ""),
        "status": 200,
        "method": "SYSTEM",
        "path": "auth.acl",
        "duration_ms": 0.0,
        "ip": "",
        "created_at": datetime.now(_UTC),
        "trace_id": "",
    }
    if detail:
        document["detail"] = detail
    get_audit_logs().insert_one(document)


def _parse_day(value: str | None, *, end: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value[:10])
    except ValueError:
        return None
    bound = datetime.combine(parsed, time.min, tzinfo=LOCAL_TZ)
    if end:
        bound += timedelta(days=1)
    return bound.astimezone(_UTC)


def _filter(
    *,
    action: str | None = None,
    actor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if action and action.strip():
        pattern = re.escape(action.strip())
        query["$or"] = [
            {"action": {"$regex": pattern, "$options": "i"}},
            {"path": {"$regex": pattern, "$options": "i"}},
            {"method": {"$regex": pattern, "$options": "i"}},
        ]
    if actor and actor.strip():
        query["actor"] = {"$regex": re.escape(actor.strip()), "$options": "i"}
    created: dict[str, datetime] = {}
    start = _parse_day(start_date)
    end = _parse_day(end_date, end=True)
    if start is not None:
        created["$gte"] = start
    if end is not None:
        created["$lt"] = end
    if created:
        query["created_at"] = created
    return query


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=_UTC)
    return value.astimezone(_UTC).isoformat().replace("+00:00", "Z")


def _log_public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row.get("_id")),
        "time": _iso(row.get("created_at") or datetime.now(_UTC)),
        "action": str(row.get("action") or ""),
        "actor": str(row.get("actor") or ""),
        "status": int(row.get("status") or 0),
        "detail": {
            "path": str(row.get("path") or ""),
            "method": str(row.get("method") or ""),
            "latency_ms": float(row.get("duration_ms") or 0.0),
            "ip": str(row.get("ip") or ""),
        },
    }


def _stats(query: dict[str, Any]) -> dict[str, Any]:
    collection = get_audit_logs()
    total = collection.count_documents(query)
    by_action = [
        {"action": str(row["_id"] or ""), "count": int(row["count"])}
        for row in collection.aggregate(
            [
                {"$match": query},
                {"$group": {"_id": "$action", "count": {"$sum": 1}}},
                {"$sort": {"count": -1, "_id": 1}},
            ]
        )
        if row.get("_id")
    ]
    by_path = [
        {"path": str(row["_id"] or ""), "count": int(row["count"])}
        for row in collection.aggregate(
            [
                {"$match": query},
                {"$group": {"_id": "$path", "count": {"$sum": 1}}},
                {"$sort": {"count": -1, "_id": 1}},
            ]
        )
        if row.get("_id")
    ]
    by_day = [
        {"date": str(row["_id"] or ""), "count": int(row["count"])}
        for row in collection.aggregate(
            [
                {"$match": query},
                {
                    "$group": {
                        "_id": {
                            "$dateToString": {
                                "format": "%Y-%m-%d",
                                "date": "$created_at",
                                "timezone": "Asia/Shanghai",
                            }
                        },
                        "count": {"$sum": 1},
                    }
                },
                {"$sort": {"_id": -1}},
            ]
        )
        if row.get("_id")
    ]
    return {
        "total": total,
        "actionTypes": len(by_action),
        "byAction": by_action,
        "byDay": by_day,
        "byPath": by_path,
    }


def query_logs(
    *,
    action: str | None = None,
    actor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    query = _filter(action=action, actor=actor, start_date=start_date, end_date=end_date)
    collection = get_audit_logs()
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("created_at", -1)
        .skip(max(0, (page - 1) * page_size))
        .limit(page_size)
    )
    return {
        "total": total,
        "items": [_log_public(row) for row in cursor],
        "stats": _stats(query),
    }


def stats(
    *,
    action: str | None = None,
    actor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    return _stats(_filter(action=action, actor=actor, start_date=start_date, end_date=end_date))
