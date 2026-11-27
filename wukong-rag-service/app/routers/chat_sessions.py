"""问答会话 CRUD 与会话内非流式消息。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.v1.deps import get_current_user
from app.models.baseGraph import rag_graph
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageOut,
    ChatSessionCreate,
    ChatSessionOut,
    DeleteSessionOut,
)
from app.service import chat_sessions

router = APIRouter(prefix="/chat/sessions", tags=["问答会话"])


@router.get("", response_model=list[ChatSessionOut], summary="会话列表")
def list_sessions(user: dict = Depends(get_current_user)) -> list[dict]:
    return chat_sessions.list_sessions(str(user["_id"]))


@router.post("", response_model=ChatSessionOut, status_code=201, summary="新建会话")
def create_session(
    payload: ChatSessionCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    return chat_sessions.create_session(str(user["_id"]), payload.title)


@router.delete("/{session_id}", response_model=DeleteSessionOut, summary="删除会话")
def delete_session(
    session_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    if not chat_sessions.delete_session(session_id, str(user["_id"])):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return {"deleted": True, "id": session_id}


@router.get(
    "/{session_id}/messages",
    response_model=list[ChatMessageOut],
    summary="会话消息列表",
)
def list_messages(
    session_id: str,
    user: dict = Depends(get_current_user),
) -> list[dict]:
    messages = chat_sessions.list_messages(session_id, str(user["_id"]))
    if messages is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return messages


@router.post(
    "/{session_id}/messages",
    response_model=ChatMessageOut,
    status_code=201,
    summary="发送消息并返回助手回答",
)
def create_message(
    session_id: str,
    payload: ChatMessageCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    user_id = str(user["_id"])
    session = chat_sessions.get_session(session_id, user_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    department = str(user.get("department_id") or "").strip()
    if not department:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="当前用户未配置部门",
        )

    content = payload.content.strip()
    chat_sessions.add_message(session_id, user_id, "user", content)
    if session.get("title") in ("", "新会话"):
        chat_sessions.touch_session(
            session_id,
            user_id,
            title=chat_sessions.next_session_title(content),
        )

    result = rag_graph.run(
        content,
        department,
        roles=list(user.get("roles") or []),
        clearance=str(user.get("clearance") or ""),
    )
    citations = [
        {
            "id": str(item.get("id") or ""),
            "title": str(item.get("file_name") or item.get("title") or "资料"),
            "file_name": str(item.get("file_name") or ""),
            "chunkNo": item.get("chunk_index"),
            "chunk_index": item.get("chunk_index"),
            "score": item.get("score"),
            "page": max(1, int(item.get("page") or 1)),
            "source": str(item.get("source") or "document_upload"),
            "security_level": str(item.get("security_level") or "internal"),
            "similarity": item.get("dense_score"),
            "rerank_score": item.get("rerank_score"),
            "scoreType": (
                "rerank"
                if item.get("rerank_score") is not None
                else ("cosine" if (item.get("dense_score") or 0) > 0 else "fusion")
            ),
        }
        for item in (result.get("citations") or [])
    ]
    assistant = chat_sessions.add_message(
        session_id,
        user_id,
        "assistant",
        str(result.get("answer") or ""),
        citations,
    )
    if assistant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return assistant
