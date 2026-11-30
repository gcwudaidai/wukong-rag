"""流式问答 SSE：先查 Redis，再跑 LangGraph，逐段推送 delta/citations/done。"""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
import time
from typing import Any, AsyncIterator, Iterator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from app.api.v1.deps import get_current_user
from app.core import tracing
from app.core.config import settings
from app.datas import semantic_cache
from app.datas.chart_cache import build_chart_cache_key, cache_get, cache_set
from app.datas.metadata_store import metadata_store
from app.models.baseGraph import rag_graph
from app.schemas.chat import ChartRequest
from app.service import chat_sessions, observability

logger = logging.getLogger(__name__)

router = APIRouter(tags=["流式问答"])

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
    "X-Cache-Layer": "l1",
}


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _done_line() -> str:
    return "data: [DONE]\n\n"


def _citation(item: dict[str, Any]) -> dict[str, Any]:
    title = item.get("title") or item.get("file_name") or item.get("fileName") or "资料"
    chunk_no = item.get("chunkNo")
    if chunk_no is None:
        chunk_no = item.get("chunk_index")
    similarity = item.get("dense_score")
    rerank_score = item.get("rerank_score")
    if rerank_score is not None:
        score_type = "rerank"
    elif similarity is not None and float(similarity) > 0:
        score_type = "cosine"
    else:
        score_type = "fusion"
    return {
        "id": str(item.get("id") or item.get("chunk_id") or ""),
        "title": str(title),
        "file_name": str(item.get("file_name") or title),
        "chunkNo": chunk_no,
        "chunk_index": chunk_no,
        "score": item.get("score"),
        # 展示用：语义相似度 / 精排相关度；RRF 只保留在 score 里用于排序
        "similarity": similarity,
        "rerank_score": rerank_score,
        "scoreType": score_type,
        "page": max(1, int(item.get("page") or 1)),
        "source": str(item.get("source") or "document_upload"),
        "security_level": str(item.get("security_level") or "internal"),
    }


def _citations(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [_citation(item) for item in (items or [])]


def _text_chunks(text: str, size: int = 24) -> Iterator[str]:
    for start in range(0, len(text), size):
        yield text[start : start + size]


async def _replay(
    cached: dict[str, Any],
    session_id: str,
    message_id: str | None,
    *,
    trace_id: str = "",
    cache_type: str = "l1_exact",
    semantic_similarity: float | None = None,
) -> AsyncIterator[str]:
    """缓存命中：按答案文本回放，事件结构与实时生成一致。

    缓存里的回答是完整文本，若一次性把 20 多个 delta 推给浏览器，前端只会渲染
    一次「整段出现」。这里按小节拍逐段下发，并在段间让出事件循环，保证缓存命中
    时也能看到和真实模型一样的流式过程。
    """
    answer = str(cached.get("answer") or "")
    for piece in _text_chunks(answer, size=12):
        yield _sse({"type": "delta", "content": piece})
        await asyncio.sleep(0.03)
    yield _sse({"type": "citations", "citations": cached.get("citations") or []})
    yield _sse(
        {
            "type": "done",
            "session_id": session_id,
            "message_id": message_id,
            "cached": True,
            "cache": cache_type,
            "semantic_similarity": semantic_similarity,
            "trace_id": trace_id,
            "spans": tracing.trace_payload()["spans"] if tracing.trace_payload() else [],
            "model": cached.get("model") or "",
            "requested_model": cached.get("requested_model") or "",
            "route_reason": cached.get("route_reason") or "",
            "token_usage": cached.get("token_usage") or {},
            "cost": float(cached.get("cost") or 0.0),
            "degradations": cached.get("degradations") or [],
            "fallback": bool(cached.get("fallback")),
        }
    )
    yield _done_line()


def _live(
    *,
    question: str,
    department_id: str,
    session_id: str,
    user_id: str,
    cache_key: str,
    knowledge_base_id: str | None = None,
    roles: list[str] | None = None,
    clearance: str | None = None,
    trace_id: str = "",
    semantic_scope: str = "",
    started_ms: float = 0.0,
) -> Iterator[str]:
    """未命中：后台线程跑图，主线程按队列顺序推送；答案在生成线程内落库。"""
    #建一个 queue.Queue() 队列，当传声筒用。
    events: queue.Queue[tuple[str, Any]] = queue.Queue()
    #模型每吐一个字，就往队列里塞 ("delta", 文字)
    def on_delta(text: str) -> None:
        if text:
            events.put(("delta", text))

    def producer() -> None:
        try:
            result = rag_graph.run(
                question,
                department_id,
                on_delta=on_delta,
                knowledge_base_id=knowledge_base_id,
                roles=roles,
                clearance=clearance,
                trace_id=trace_id,
            )
            citations = _citations(result.get("citations") or [])
            assistant = chat_sessions.add_message(
                session_id,
                user_id,
                "assistant",
                str(result.get("answer") or ""),
                citations,
            )
            payload = {
                "answer": str(result.get("answer") or ""),
                "citations": citations,
                "model": result.get("model") or "",
                "complexity": result.get("complexity") or 0.0,
                "fallback": bool(result.get("fallback")),
                "error": result.get("error") or "",
                "rewritten_question": result.get("rewritten_question") or "",
                "requested_model": result.get("requested_model") or "",
                "route_reason": result.get("route_reason") or "",
                "token_usage": result.get("token_usage") or {},
                "cost": float(result.get("cost") or 0.0),
                "degradations": result.get("degradations") or [],
                "trace_id": result.get("trace_id") or trace_id,
            }
            if payload["answer"] and not payload["error"]:
                cache_set(cache_key, payload)
                if semantic_scope:
                    threading.Thread(
                        target=semantic_cache.store,
                        args=(question, semantic_scope, payload),
                        name="semantic-cache-write",
                        daemon=True,
                    ).start()
            observability.record_chart(
                trace_id=str(payload.get("trace_id") or trace_id),
                user_id=user_id,
                cache="l1_miss",
                latency_ms=(time.monotonic() - started_ms) * 1000,
                model=str(payload.get("model") or ""),
                degradations=list(payload.get("degradations") or []),
                token_usage=payload.get("token_usage") or {},
                cost=float(payload.get("cost") or 0.0),
            )
            events.put(("result", {"result": payload, "message_id": assistant["id"] if assistant else None}))
        except Exception as exc:  # noqa: BLE001 - 流式接口不能把异常抛给前端
            logger.exception("流式问答生成失败")
            events.put(("error", str(exc) or "生成失败"))

    threading.Thread(target=producer, daemon=True, name="chart-producer").start()

    while True:
        kind, payload = events.get()
        if kind == "delta":
            yield _sse({"type": "delta", "content": str(payload)})
            # 模型 token 可能瞬时到达一大串，若立刻全部下发，浏览器会一次性渲染完。
            # 这里按 token 小节拍放慢，保证肉眼可见的逐字效果。
            time.sleep(0.012)
            continue
        if kind == "error":
            yield _sse({"type": "error", "message": str(payload)})
            yield _sse(
                {
                    "type": "done",
                    "session_id": session_id,
                    "message_id": None,
                    "cached": False,
                    "fallback": True,
                }
            )
            yield _done_line()
            return
        if kind == "result":
            result = payload["result"]
            yield _sse({"type": "citations", "citations": result.get("citations") or []})
            yield _sse(
                {
                    "type": "done",
                    "session_id": session_id,
                    "message_id": payload.get("message_id"),
                    "cached": False,
                    "cache": "l1_miss",
                    "model": result.get("model") or "",
                    "requested_model": result.get("requested_model") or "",
                    "route_reason": result.get("route_reason") or "",
                    "token_usage": result.get("token_usage") or {},
                    "cost": float(result.get("cost") or 0.0),
                    "degradations": result.get("degradations") or [],
                    "trace_id": result.get("trace_id") or trace_id,
                    "spans": result.get("spans") or [],
                    "fallback": bool(result.get("fallback")),
                }
            )
            yield _done_line()
            return


@router.post("/chart", summary="流式知识库问答")
def chart(
    payload: ChartRequest,
    request: Request,
    user: dict = Depends(get_current_user),
) -> StreamingResponse:
    """SSE 问答入口；session_id 为空时自动创建会话。"""
    user_id = str(user["_id"])
    question = payload.question.strip()
    department = str(user.get("department_id") or "").strip()
    if not department:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="department_id 不能为空",
        )

    knowledge_base_id = (payload.knowledge_base_id or "").strip() or None
    if knowledge_base_id:
        knowledge_base = metadata_store.get_knowledge_base(knowledge_base_id)
        if knowledge_base is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="知识库不存在",
            )
        if str(knowledge_base.get("department_id") or "") != department:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="知识库不属于当前部门",
            )

    session = chat_sessions.ensure_session(
        payload.session_id,
        user_id,
        title=chat_sessions.next_session_title(question),
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    session_id = session["id"]
    #  问题先添加到数据库中
    chat_sessions.add_message(session_id, user_id, "user", question)

    trace_id = str(getattr(request.state, "trace_id", "") or "")
    started_ms = time.monotonic()
    #权限范围
    semantic_scope = semantic_cache.permission_scope(
        department_id=department,
        knowledge_base_id=knowledge_base_id,
        roles=list(user.get("roles") or []),
        clearance=str(user.get("clearance") or ""),
    )
    #问题+部门+角色+密级 拼成缓存 key
    cache_key = build_chart_cache_key(
        question,
        department,
        knowledge_base_id=knowledge_base_id,
        roles=list(user.get("roles") or []),
        clearance=str(user.get("clearance") or ""),
    )
    cached = cache_get(cache_key)
    #记录这次命中了哪一层缓存，默认先假设是 L1 精确缓存（问题原文完全一致）。
    cache_type = "l1_exact"
    #语义相似度，只有走语义命中时才有值，否则是 None。这两个值后面会写进埋点和 SSE 响应头。
    semantic_similarity: float | None = None
    if not (cached and cached.get("answer")): #只有精确缓存没命中，才继续查语义缓存
        with tracing.span("semantic_cache", scope=semantic_scope[:12]):
            # 把问题转成向量
            semantic_hit = semantic_cache.lookup(question, semantic_scope)
        if semantic_hit:
            cached = semantic_hit.get("value")
            cache_type = "l1_semantic"#L1 语义缓存
            semantic_similarity = float(semantic_hit.get("similarity") or 0.0)
    #命中缓存
    if cached and cached.get("answer"):
        assistant = chat_sessions.add_message(
            session_id,
            user_id,
            "assistant",
            str(cached.get("answer") or ""),
            _citations(cached.get("citations") or []),
        )
        threading.Thread(
            target=observability.record_chart,
            kwargs={
                "trace_id": trace_id,
                "user_id": user_id,
                "cache": cache_type,
                "latency_ms": (time.monotonic() - started_ms) * 1000,
                "model": str(cached.get("model") or ""),
                "degradations": list(cached.get("degradations") or []),
                "token_usage": cached.get("token_usage") or {},
                "cost": float(cached.get("cost") or 0.0),
                "semantic_similarity": semantic_similarity,
            },
            name="observability-cache",
            daemon=True,
        ).start()
        return StreamingResponse(
            _replay(
                cached,
                session_id,
                assistant["id"] if assistant else None,
                trace_id=trace_id,
                cache_type=cache_type,
                semantic_similarity=semantic_similarity,
            ),
            media_type="text/event-stream",
            headers={**SSE_HEADERS, "X-Cache-Layer": cache_type},
        )
    #既没有 精确  有没有  语义缓存
    return StreamingResponse(
        _live(
            question=question,
            department_id=department,
            session_id=session_id,
            user_id=user_id,
            cache_key=cache_key,
            knowledge_base_id=knowledge_base_id,
            roles=list(user.get("roles") or []),
            clearance=str(user.get("clearance") or ""),
            trace_id=trace_id,
            semantic_scope=semantic_scope,
            started_ms=started_ms,
        ),
        media_type="text/event-stream",
        headers={**SSE_HEADERS, "X-Cache-Layer": "l1_miss"},
    )
