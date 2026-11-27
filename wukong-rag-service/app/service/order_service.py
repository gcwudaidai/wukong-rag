"""工单业务：编号、状态流转、评论与事件记录（MongoDB）。"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from typing import Any

from pymongo.errors import DuplicateKeyError

from app.datas.mongo import get_order_events, get_orders

STATUS_LABELS: dict[str, str] = {
    "pending": "待处理",
    "processing": "处理中",
    "resolved": "已解决",
    "closed": "已关闭",
}

# 前端 / 后端统一的状态流转：进入处理 → 解决 → 关闭；解决/关闭后可重开为 pending
STATUS_FLOW: dict[str, set[str]] = {
    "pending": {"processing"},
    "processing": {"resolved"},
    "resolved": {"closed", "pending"},
    "closed": {"pending"},
}

ASSIGNEES: tuple[dict[str, str], ...] = (
    {"id": "u_lin", "name": "林工"},
    {"id": "u_zhao", "name": "赵工"},
    {"id": "u_chen", "name": "陈工"},
    {"id": "u_mao", "name": "毛工"},
)
_ASSIGNEE_NAMES = {item["id"]: item["name"] for item in ASSIGNEES}


class OrderNotFoundError(LookupError):
    """工单不存在。"""


def _now() -> str:
    # 微秒精度：同一秒内连续操作（创建→流转→评论）也能稳定排序时间线
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _new_code() -> str:
    day = datetime.now().astimezone().strftime("%Y%m%d")
    return f"WO-{day}-{secrets.token_hex(3).upper()}"


def _actor(user: dict[str, Any]) -> str:
    return str(user.get("display_name") or user.get("username") or "用户")


def _actor_id(user: dict[str, Any]) -> str:
    return str(user.get("_id") or "")


def _assignee_name(assignee_id: str) -> str:
    return _ASSIGNEE_NAMES.get(assignee_id, "未分配")


def _order_public(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "code": str(doc.get("code") or ""),
        "title": str(doc.get("title") or ""),
        "description": str(doc.get("description") or ""),
        "status": doc.get("status") or "pending",
        "priority": doc.get("priority") or "medium",
        "assigneeId": str(doc.get("assignee_id") or ""),
        "assigneeName": str(doc.get("assignee_name") or "未分配"),
        "reporter": str(doc.get("reporter") or ""),
        "createdAt": str(doc.get("created_at") or ""),
        "updatedAt": str(doc.get("updated_at") or ""),
    }


def _event_public(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "orderId": str(doc.get("order_id") or ""),
        "type": doc.get("type") or "status",
        "from": doc.get("from"),
        "to": doc.get("to"),
        "actor": str(doc.get("actor") or ""),
        "content": doc.get("content"),
        "createdAt": str(doc.get("created_at") or ""),
    }


def _record_event(
    *,
    order_id: str,
    event_type: str,
    actor: str,
    actor_id: str,
    content: str | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
) -> dict[str, Any]:
    event = {
        "_id": _new_id("evt"),
        "order_id": order_id,
        "type": event_type,
        "from": from_status,
        "to": to_status,
        "actor": actor,
        "actor_id": actor_id,
        "content": content,
        "created_at": _now(),
    }
    get_order_events().insert_one(event)
    return _event_public(event)


def _require_order(order_id: str) -> dict[str, Any]:
    order = get_orders().find_one({"_id": order_id})
    if order is None:
        raise OrderNotFoundError(order_id)
    return order


def list_assignees() -> list[dict[str, str]]:
    return [dict(item) for item in ASSIGNEES]


def create_order(payload: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("请输入工单标题")
    description = str(payload.get("description") or "").strip()
    priority = str(payload.get("priority") or "medium")
    assignee_id = str(payload.get("assignee_id") or "").strip()
    if not assignee_id:
        raise ValueError("请选择处理人")

    reporter = _actor(user)
    reporter_id = _actor_id(user)
    now = _now()
    order = {
        "_id": _new_id("ord"),
        "code": _new_code(),
        "title": title,
        "description": description,
        "status": "pending",
        "priority": priority,
        "assignee_id": assignee_id,
        "assignee_name": _assignee_name(assignee_id),
        "reporter": reporter,
        "reporter_id": reporter_id,
        "created_at": now,
        "updated_at": now,
    }

    # 工单号冲突概率极低；冲突时换一个再试，避免 500
    for _ in range(5):
        try:
            get_orders().insert_one(order)
            break
        except DuplicateKeyError:
            order["code"] = _new_code()
    else:  # pragma: no cover - 仅极端冲突
        raise ValueError("工单号生成失败，请重试")

    _record_event(
        order_id=order["_id"],
        event_type="created",
        actor=reporter,
        actor_id=reporter_id,
        content="提交了工单",
    )
    return _order_public(order)


def list_orders(
    *,
    status: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if status and status != "all":
        query["status"] = status
    text = (keyword or "").strip()
    if text:
        pattern = re.compile(re.escape(text), re.IGNORECASE)
        query["$or"] = [
            {"title": pattern},
            {"description": pattern},
            {"code": pattern},
        ]

    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    collection = get_orders()
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("updated_at", -1)
        .skip((page - 1) * page_size)
        .limit(page_size)
    )
    items = [_order_public(doc) for doc in cursor]

    counts = {"all": collection.count_documents({})}
    for state in ("pending", "processing", "resolved", "closed"):
        counts[state] = collection.count_documents({"status": state})

    return {"total": total, "items": items, "counts": counts}


def get_order(order_id: str) -> dict[str, Any]:
    return _order_public(_require_order(order_id))


def update_status(order_id: str, next_status: str, user: dict[str, Any]) -> dict[str, Any]:
    order = _require_order(order_id)
    current = str(order.get("status") or "pending")
    allowed = STATUS_FLOW.get(current, set())
    if next_status not in allowed:
        raise ValueError(
            f"不能从「{STATUS_LABELS.get(current, current)}」"
            f"流转到「{STATUS_LABELS.get(next_status, next_status)}」"
        )

    now = _now()
    get_orders().update_one(
        {"_id": order_id},
        {"$set": {"status": next_status, "updated_at": now}},
    )
    event_type = "reopened" if next_status == "pending" else "status"
    content = "重新打开了工单" if event_type == "reopened" else (
        f"状态变更为「{STATUS_LABELS.get(next_status, next_status)}」"
    )
    _record_event(
        order_id=order_id,
        event_type=event_type,
        actor=_actor(user),
        actor_id=_actor_id(user),
        content=content,
        from_status=current,
        to_status=next_status,
    )
    return _order_public(get_orders().find_one({"_id": order_id}) or order)


def add_comment(order_id: str, content: str, user: dict[str, Any]) -> dict[str, Any]:
    _require_order(order_id)
    text = content.strip()
    if not text:
        raise ValueError("评论内容不能为空")

    actor = _actor(user)
    actor_id = _actor_id(user)
    event = _record_event(
        order_id=order_id,
        event_type="comment",
        actor=actor,
        actor_id=actor_id,
        content=text,
    )
    get_orders().update_one(
        {"_id": order_id},
        {"$set": {"updated_at": event["createdAt"]}},
    )
    return {
        "id": event["id"],
        "orderId": order_id,
        "author": actor,
        "content": text,
        "createdAt": event["createdAt"],
    }


def list_events(order_id: str) -> list[dict[str, Any]]:
    _require_order(order_id)
    cursor = (
        get_order_events()
        .find({"order_id": order_id})
        .sort("created_at", -1)
    )
    return [_event_public(doc) for doc in cursor]
