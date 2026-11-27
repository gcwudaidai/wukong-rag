"""混合检索接口：向量 + 关键词 RRF，可按需 DashScope 精排。"""
# 稠密路 Top30 ─┐
#               ├─ RRF 等权融合（各 50%）→ 取前 max(limit×2, 20) 条
# 关键词路 Top30 ─┘
#                         ↓
#               精排（rerank_top_n=20）← 这一步才是"重排"，不是融合
#                         ↓
#               最终 top_k（默认 8，问答用 rag_top_k）

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.v1.deps import get_current_user
from app.schemas.retrieval import RetrievalSearchRequest, RetrievalSearchResponse
from app.service import retrieval

router = APIRouter(prefix="/search", tags=["检索"])


@router.post("", response_model=RetrievalSearchResponse, summary="知识库混合检索")
def search_knowledge(
    payload: RetrievalSearchRequest,
    user: dict = Depends(get_current_user),
) -> RetrievalSearchResponse:
    """按当前登录身份做部门/密级/角色 ACL 过滤；admin 可跨部门。"""
    department_id = str(user.get("department_id") or "").strip()
    if not department_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="当前用户未分配部门，无法检索",
        )
    result = retrieval.search(
        payload.query,
        department_id,
        top_k=payload.top_k,
        use_rerank=payload.use_rerank,
        roles=list(user.get("roles") or []),
        clearance=str(user.get("clearance") or ""),
    )
    # 裸检索：显式给出 Milvus 稠密向量的“近似相似度/距离”，不经过生成或 RRF 文案包装。
    for item in result.get("items") or []:
        similarity = max(0.0, min(1.0, float(item.get("dense_score") or 0.0)))
        item["approx_similarity"] = round(similarity, 6)
        item["distance"] = round(1.0 - similarity, 6)
    return RetrievalSearchResponse(**result)
