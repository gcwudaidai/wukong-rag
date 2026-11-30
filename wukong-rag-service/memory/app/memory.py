"""短期会话记忆 + 长期语义记忆。

短期记忆：每个 session 最近 N 条消息进入当前提示词。
长期记忆：从对话中抽取稳定事实/偏好，BGE 向量化后存 SQLite；每次提问按余弦
相似度取回，再注入 system prompt。
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime
from typing import Any

import numpy as np

from . import db
from .config import settings
from .embeddings import cosine_scores, embed_texts, from_blob, to_blob

MEMORY_EXTRACT_PROMPT = """你是一个记忆抽取器。请从这一轮对话中提取“值得长期记住”的稳定信息。
只提取用户明确表达的事实、偏好、身份、目标、长期约束；不要提取寒暄、一次性问题、助手猜测。
最多 3 条，每条不超过 {max_chars} 字；没有则返回空数组。
只输出 JSON，不要 Markdown：
{{"memories":[{{"content":"用户偏好...","importance":0.8}}]}}
importance 取值 0 到 1，越稳定越重要。

用户：{user_text}
助手：{assistant_text}
"""


class MemoryNotFound(Exception):
    pass


class MemoryAccessError(Exception):
    pass


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _dict(row: Any) -> dict:
    return dict(row) if row is not None else {}


def _public_memory(row: Any) -> dict:
    data = _dict(row)
    data.pop("embedding", None)
    return data


# ---------------------------------------------------------------------------
# 会话与短期记忆
# ---------------------------------------------------------------------------


def create_session(user_id: str, title: str | None = None) -> dict:
    session_id = _id("sess")#生成会话 ID
    stamp = now_iso()
    clean_title = (title or "新对话").strip()[:40] or "新对话"
    with db.session() as conn:
        conn.execute(
            "INSERT INTO sessions(id, user_id, title, created_at, updated_at) VALUES (?,?,?,?,?)",
            (session_id, user_id, clean_title, stamp, stamp),
        )
    return {"id": session_id, "user_id": user_id, "title": clean_title, "created_at": stamp, "updated_at": stamp}


def get_session(session_id: str) -> dict:
    with db.session() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not row:
        raise MemoryNotFound("会话不存在")
    return _dict(row)


def ensure_session(session_id: str | None, user_id: str, first_message: str) -> dict:
    if not session_id:
        title = first_message.strip().replace("\n", " ")[:28] or "新对话"
        return create_session(user_id, title)
    session = get_session(session_id)
    if session["user_id"] != user_id:
        raise MemoryAccessError("会话不属于当前用户")
    if session["title"] == "新对话" and first_message.strip():
        title = first_message.strip().replace("\n", " ")[:28]
        with db.session() as conn:
            conn.execute("UPDATE sessions SET title=?, updated_at=? WHERE id=?", (title, now_iso(), session_id))
        session["title"] = title
    return session


def list_sessions(user_id: str) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            """
            SELECT s.*,
                   (SELECT COUNT(*) FROM messages m WHERE m.session_id=s.id) AS message_count,
                   (SELECT content FROM messages m WHERE m.session_id=s.id ORDER BY m.id DESC LIMIT 1) AS last_message
            FROM sessions s
            WHERE s.user_id=?
            ORDER BY s.updated_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [_dict(row) for row in rows]


def add_message(session_id: str, role: str, content: str) -> dict:
    stamp = now_iso()
    with db.session() as conn:
        cursor = conn.execute(
            "INSERT INTO messages(session_id, role, content, created_at) VALUES (?,?,?,?)",
            (session_id, role, content, stamp),
        )
        conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (stamp, session_id))
        message_id = cursor.lastrowid
    return {"id": message_id, "session_id": session_id, "role": role, "content": content, "created_at": stamp}


def get_messages(session_id: str, limit: int | None = None) -> list[dict]:
    with db.session() as conn:
        if limit:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (session_id, limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM messages WHERE session_id=? ORDER BY id ASC", (session_id,)).fetchall()
    return [_dict(row) for row in rows]


def count_messages(session_id: str) -> int:
    with db.session() as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM messages WHERE session_id=?", (session_id,)).fetchone()
    return int(row["n"])

# 取最近 10 条，形成短期窗口
def short_term_messages(session_id: str, limit: int | None = None) -> list[dict]:
    return get_messages(session_id, limit or settings.short_term_messages)


def delete_session(session_id: str, user_id: str) -> None:
    session = get_session(session_id)
    if session["user_id"] != user_id:
        raise MemoryAccessError("会话不属于当前用户")
    with db.session() as conn:
        conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))


# ---------------------------------------------------------------------------
# 长期记忆
# ---------------------------------------------------------------------------


def _memory_vector(text: str, *, is_query: bool = False) -> np.ndarray:
    vectors = embed_texts([text], is_query=is_query)
    return np.asarray(vectors[0], dtype=np.float32)


def add_memory(
    user_id: str,
    content: str,
    *,
    session_id: str | None = None,
    importance: float = 0.5,
    vector: np.ndarray | None = None,
) -> tuple[dict, bool]:
    """新增长期记忆；语义重复则合并到旧记忆，返回 (记忆, 是否新增)。"""
    content = (content or "").strip()[: settings.max_memory_chars]
    if not content:
        raise ValueError("记忆内容不能为空")
    if vector is None:
        vector = _memory_vector(content)
    stamp = now_iso()

    with db.session() as conn:
        rows = conn.execute("SELECT * FROM memories WHERE user_id=?", (user_id,)).fetchall()
        best_row = None
        best_score = -1.0
        for row in rows:
            score = float(cosine_scores(vector, from_blob(row["embedding"]).reshape(1, -1))[0])
            if score > best_score:
                best_score = score
                best_row = row
        if best_row is not None and best_score >= settings.memory_dedupe_score:
            conn.execute(
                "UPDATE memories SET importance=MAX(importance, ?), last_used_at=? WHERE id=?",
                (float(importance), stamp, best_row["id"]),
            )
            updated = conn.execute("SELECT * FROM memories WHERE id=?", (best_row["id"],)).fetchone()
            return _public_memory(updated), False

        memory_id = _id("mem")
        conn.execute(
            """
            INSERT INTO memories(id, user_id, session_id, content, importance, embedding, created_at, last_used_at, use_count)
            VALUES (?,?,?,?,?,?,?,?,0)
            """,
            (memory_id, user_id, session_id, content, float(importance), to_blob(vector), stamp, stamp),
        )
        row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    return _public_memory(row), True


def list_memories(user_id: str) -> list[dict]:
    with db.session() as conn:
        rows = conn.execute(
            "SELECT * FROM memories WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    return [_public_memory(row) for row in rows]


def search_memories(user_id: str, query: str, top_k: int | None = None) -> list[dict]:
    query = (query or "").strip()
    if not query:
        return []
    with db.session() as conn:
        rows = conn.execute("SELECT * FROM memories WHERE user_id=?", (user_id,)).fetchall()
    if not rows:
        return []

    query_vector = _memory_vector(query, is_query=True)
    matrix = np.vstack([from_blob(row["embedding"]) for row in rows])
    scores = cosine_scores(query_vector, matrix)
    ranked = sorted(
        ((float(score), row) for score, row in zip(scores, rows) if float(score) >= settings.memory_min_score),
        key=lambda item: item[0],
        reverse=True,
    )[: (top_k or settings.long_term_top_k)]
    if not ranked:
        return []

    selected = []
    stamp = now_iso()
    with db.session() as conn:
        for score, row in ranked:
            conn.execute(
                "UPDATE memories SET last_used_at=?, use_count=use_count+1 WHERE id=?",
                (stamp, row["id"]),
            )
            item = _public_memory(row)
            item["score"] = round(score, 4)
            selected.append(item)
    return selected


def delete_memory(user_id: str, memory_id: str) -> bool:
    with db.session() as conn:
        cursor = conn.execute("DELETE FROM memories WHERE id=? AND user_id=?", (memory_id, user_id))
    return cursor.rowcount > 0


def format_memory_context(memories: list[dict]) -> str:
    if not memories:
        return ""
    lines = ["以下是用户过去明确提供、已确认的长期记忆；与当前问题相关时必须优先采用："]
    for item in memories:
        lines.append(f"- {item['content']}")
    return "\n".join(lines)


def build_system_prompt(memories: list[dict]) -> str:
    memory_text = format_memory_context(memories)
    rules = (
        "你是一个有记忆的本地 AI 助手，回答要直接、简洁。\n"
        "规则：\n"
        "1. 长期记忆是用户过去明确提供的事实，和当前会话上下文同等有效。\n"
        "2. 用户询问长期记忆中的内容时，直接依据下列记忆回答；不要因为本轮对话"
        "没有出现该信息就否认它。\n"
        "3. 只有记忆与问题无关或彼此冲突时，才说明不确定；不要编造用户没有说过的事实。\n"
        "4. 如果用户询问一个具体事实、编号或“暗号”，但当前对话和长期记忆都没有，"
        "必须直接回答“我不知道，当前上下文没有这条信息”，禁止猜测、补全或仿造编号。\n"
    )
    return rules + (memory_text if memory_text else "当前没有检索到相关长期记忆。")


# ---------------------------------------------------------------------------
# 记忆抽取
# ---------------------------------------------------------------------------


def _parse_json_payload(text: str) -> list[dict]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = min([idx for idx in (cleaned.find("["), cleaned.find("{")) if idx >= 0], default=-1)
    if start > 0:
        cleaned = cleaned[start:]
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, dict):
        payload = payload.get("memories") or payload.get("facts") or []
    return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []


async def extract_memories(
    *,
    user_id: str,
    session_id: str,
    user_text: str,
    assistant_text: str,
) -> list[dict]:
    """从一轮对话抽长期记忆；失败不阻断聊天。"""
    from . import llm  # 延迟导入，便于测试替换

    if not llm.is_configured():
        return []
    prompt = MEMORY_EXTRACT_PROMPT.format(
        max_chars=settings.max_memory_chars,
        user_text=user_text[:4000],
        assistant_text=assistant_text[:4000],
    )
    try:
        raw = await llm.chat(
            [{"role": "system", "content": "你只输出 JSON。"}, {"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=500,
        )
    except Exception:
        return []

    stored: list[dict] = []
    for item in _parse_json_payload(raw)[:3]:
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        try:
            importance = max(0.0, min(1.0, float(item.get("importance", 0.5))))
        except (TypeError, ValueError):
            importance = 0.5
        try:
            memory, _ = await asyncio.to_thread(
                add_memory,
                user_id,
                content,
                session_id=session_id,
                importance=importance,
            )
            stored.append(memory)
        except Exception:
            continue
    return stored


def stats(user_id: str) -> dict:
    with db.session() as conn:
        sessions = conn.execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id=?", (user_id,)).fetchone()["n"]
        messages = conn.execute(
            "SELECT COUNT(*) AS n FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=?",
            (user_id,),
        ).fetchone()["n"]
        memories = conn.execute("SELECT COUNT(*) AS n FROM memories WHERE user_id=?", (user_id,)).fetchone()["n"]
    return {"sessions": int(sessions), "messages": int(messages), "memories": int(memories)}
