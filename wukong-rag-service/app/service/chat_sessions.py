"""问答会话与消息的 MongoDB 读写。"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from app.datas.mongo import get_chat_messages, get_chat_sessions

logger = logging.getLogger(__name__)

DEFAULT_SESSION_TITLE = "新会话"
MAX_TITLE_LENGTH = 80


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _clean_title(title: str | None, fallback: str = DEFAULT_SESSION_TITLE) -> str:
    text = " ".join((title or "").split()).strip()
    return (text or fallback)[:MAX_TITLE_LENGTH]


def _title_from_question(question: str) -> str:
    text = " ".join((question or "").split()).strip()
    return (text or DEFAULT_SESSION_TITLE)[:30]


def _session_public(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "title": doc.get("title") or DEFAULT_SESSION_TITLE,
        "createdAt": doc.get("created_at") or "",
        "updatedAt": doc.get("updated_at") or "",
    }


def _citation_public(item: dict[str, Any]) -> dict[str, Any]:
    title = item.get("title") or item.get("file_name") or item.get("fileName") or "资料"
    chunk_no = item.get("chunkNo")
    if chunk_no is None:
        chunk_no = item.get("chunk_index")
    dense_score = item.get("dense_score")
    if dense_score is None:
        dense_score = item.get("similarity")
    rerank_score = item.get("rerank_score")
    score_type = item.get("scoreType")
    if not score_type:
        if rerank_score is not None:
            score_type = "rerank"
        elif (dense_score or 0) > 0:
            score_type = "cosine"
        else:
            score_type = "fusion"
    return {
        "id": str(item.get("id") or item.get("chunk_id") or ""),
        "title": str(title),
        "chunkNo": chunk_no,
        "score": item.get("score"),
        "similarity": dense_score,
        "rerank_score": rerank_score,
        "scoreType": score_type,
    }


def _message_public(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "sessionId": str(doc.get("session_id") or ""),
        "role": doc.get("role") or "assistant",
        "content": doc.get("content") or "",
        "createdAt": doc.get("created_at") or "",
        "citations": [_citation_public(c) for c in (doc.get("citations") or [])],
    }


def get_session(session_id: str, user_id: str) -> dict[str, Any] | None:
    """按会话 ID + 用户取会话，避免越权访问。"""
    return get_chat_sessions().find_one({"_id": session_id, "user_id": user_id})


def list_sessions(user_id: str, limit: int = 100) -> list[dict[str, Any]]:
    cursor = (
        get_chat_sessions()
        .find({"user_id": user_id})
        .sort("updated_at", -1)
        .limit(max(1, min(limit, 200)))
    )
    return [_session_public(doc) for doc in cursor]


def create_session(user_id: str, title: str | None = None) -> dict[str, Any]:
    now = _now()
    doc = {
        "_id": _new_id("sess"),
        "user_id": user_id,
        "title": _clean_title(title),
        "created_at": now,
        "updated_at": now,
    }
    get_chat_sessions().insert_one(doc)
    return _session_public(doc)


def ensure_session(
    session_id: str | None,
    user_id: str,
    *,
    title: str | None = None,
) -> dict[str, Any] | None:
    """有 session_id 时校验归属；没有时自动创建会话。

    前端先点「新对话」再提问时，会话已以默认标题存在；首条问题到达后
    顺手把标题改成问题摘要，否则刷新后列表里一直是「新对话」。
    """
    if session_id:
        doc = get_session(session_id, user_id)
        if doc is None:
            return None
        current = str(doc.get("title") or "")
        if title and current in ("", DEFAULT_SESSION_TITLE, "新对话"):
            new_title = _title_from_question(title)
            if new_title != current:
                touch_session(session_id, user_id, title=new_title)
                doc["title"] = new_title
        return _session_public(doc)
    return create_session(user_id, title)


def touch_session(session_id: str, user_id: str, *, title: str | None = None) -> None:
    update: dict[str, Any] = {"updated_at": _now()}
    if title:
        update["title"] = _clean_title(title)
    get_chat_sessions().update_one(
        {"_id": session_id, "user_id": user_id},
        {"$set": update},
    )


def delete_session(session_id: str, user_id: str) -> bool:
    result = get_chat_sessions().delete_one({"_id": session_id, "user_id": user_id})
    if result.deleted_count == 0:
        return False
    get_chat_messages().delete_many({"session_id": session_id, "user_id": user_id})
    return True


def list_messages(session_id: str, user_id: str) -> list[dict[str, Any]] | None:
    if get_session(session_id, user_id) is None:
        return None
    cursor = get_chat_messages().find({"session_id": session_id}).sort("created_at", 1)
    return [_message_public(doc) for doc in cursor]


def add_message(
    session_id: str,
    user_id: str,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if get_session(session_id, user_id) is None:
        return None
    now = _now()
    doc = {
        "_id": _new_id("msg"),
        "session_id": session_id,
        "user_id": user_id,
        "role": role,
        "content": content,
        "citations": list(citations or []),
        "created_at": now,
    }
    get_chat_messages().insert_one(doc)
    touch_session(session_id, user_id)
    return _message_public(doc)


def next_session_title(question: str) -> str:
    """首条问题写入会话标题（截断，保持列表可读）。"""
    return _title_from_question(question)
