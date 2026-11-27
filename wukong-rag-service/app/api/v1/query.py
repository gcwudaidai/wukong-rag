"""RAG 问答接口：检索 → 相关性评估/改写 → 按复杂度选择模型生成。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.v1.deps import get_current_user
from app.models.baseGraph import rag_graph
from app.schemas.query import RAGQueryRequest, RAGQueryResponse

router = APIRouter(prefix="/query", tags=["问答"])


@router.post("", response_model=RAGQueryResponse, summary="知识库 RAG 问答")
def answer_question(
    payload: RAGQueryRequest,
    request: Request,
    user: dict = Depends(get_current_user),#注入
) -> RAGQueryResponse:
    """按当前登录用户的部门做 ACL 检索；不信任请求体里的 department_id。"""
    department_id = str(user.get("department_id") or "").strip()
    if not department_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="当前用户未分配部门，无法问答",
        )
    try:
        result = rag_graph.run(
            payload.question,
            department_id,
            top_k=payload.top_k,
            roles=list(user.get("roles") or []),
            clearance=str(user.get("clearance") or ""),
            trace_id=str(getattr(request.state, "trace_id", "") or ""),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return RAGQueryResponse(**result)
