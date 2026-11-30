"""记忆服务 HTTP API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from . import llm, memory
from .config import settings

router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    user_id: str = Field(default_factory=lambda: settings.default_user_id)
    use_long_term: bool = True


class ChatResponse(BaseModel):
    answer: str
    session_id: str
    session_title: str
    used_memories: list[dict[str, Any]]
    short_term_messages: int
    long_term_enabled: bool = True


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    importance: float = Field(default=0.6, ge=0.0, le=1.0)
    user_id: str = Field(default_factory=lambda: settings.default_user_id)
    session_id: str | None = None


@router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "llm_configured": llm.is_configured(),
        "llm_model": settings.llm_model,
        "embedding_model": settings.embedding_model_path.name,
        "storage": "sqlite",
    }


@router.get("/sessions")
async def sessions(user_id: str = Query(default=settings.default_user_id)) -> list[dict]:
    return memory.list_sessions(user_id)


@router.get("/sessions/{session_id}")
async def session_detail(session_id: str, user_id: str = Query(default=settings.default_user_id)) -> dict:
    try:
        session = memory.get_session(session_id)
        if session["user_id"] != user_id:
            raise memory.MemoryAccessError("会话不属于当前用户")
        return {"session": session, "messages": memory.get_messages(session_id)}
    except memory.MemoryNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except memory.MemoryAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, user_id: str = Query(default=settings.default_user_id)) -> dict:
    try:
        memory.delete_session(session_id, user_id)
        return {"deleted": True}
    except memory.MemoryNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except memory.MemoryAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/memories")
async def memories(
    user_id: str = Query(default=settings.default_user_id),
    q: str | None = Query(default=None),
) -> list[dict]:
    if q:
        return memory.search_memories(user_id, q)
    return memory.list_memories(user_id)


@router.post("/memories")
async def create_memory(body: MemoryCreate) -> dict:
    item, created = memory.add_memory(
        body.user_id,
        body.content,
        session_id=body.session_id,
        importance=body.importance,
    )
    return {"memory": item, "created": created}


@router.delete("/memories/{memory_id}")
async def delete_memory(memory_id: str, user_id: str = Query(default=settings.default_user_id)) -> dict:
    deleted = memory.delete_memory(user_id, memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"deleted": True}


@router.get("/stats")
async def stats(user_id: str = Query(default=settings.default_user_id)) -> dict:
    return memory.stats(user_id)


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, background_tasks: BackgroundTasks) -> ChatResponse:
    if not llm.is_configured():
        raise HTTPException(
            status_code=503,
            detail="未配置 DeepSeek：请在 .env 设置 OPENAI_API_KEY 或 MEMORY_LLM_API_KEY",
        )

    first_message = body.message.strip()
    try:
        session = memory.ensure_session(body.session_id, body.user_id, first_message)
    except memory.MemoryNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except memory.MemoryAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    memory.add_message(session["id"], "user", first_message)
    used = memory.search_memories(body.user_id, first_message) if body.use_long_term else []
    history = memory.short_term_messages(session["id"])

    messages = [{"role": "system", "content": memory.build_system_prompt(used)}]
    messages.extend({"role": item["role"], "content": item["content"]} for item in history)

    try:
        answer = await llm.chat(messages)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    memory.add_message(session["id"], "assistant", answer)
    background_tasks.add_task(
        memory.extract_memories,
        user_id=body.user_id,
        session_id=session["id"],
        user_text=first_message,
        assistant_text=answer,
    )

    return ChatResponse(
        answer=answer,
        session_id=session["id"],
        session_title=session["title"],
        used_memories=used,
        short_term_messages=len(history),
        long_term_enabled=body.use_long_term,
    )
