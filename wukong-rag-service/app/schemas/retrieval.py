"""检索接口请求/响应模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RetrievalSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500, description="检索问题")
    top_k: int = Field(default=10, ge=1, le=50, description="返回条数")
    use_rerank: bool = Field(default=True, description="是否启用 DashScope 精排")


class RetrievalItem(BaseModel):
    chunk_id: str
    doc_id: str
    index: int = Field(ge=1)
    title: str = ""
    content: str
    page: int = Field(default=1, ge=1)
    tokens: int = Field(default=0, ge=0)
    strategy: str = ""
    department_id: str = ""
    knowledge_base_id: str = ""
    knowledge_base_name: str = ""
    file_name: str = ""
    security_level: str = "internal"
    acl_roles: list[str] = Field(default_factory=list)
    source: str = "document_upload"
    permission: dict[str, Any] = Field(default_factory=dict)
    dense_score: float = 0.0
    lexical_score: float = 0.0
    rerank_score: float | None = None
    score: float = 0.0
    distance: float = 0.0
    approx_similarity: float = 0.0


class RetrievalSearchResponse(BaseModel):
    query: str
    department_id: str
    dense_count: int = 0
    lexical_count: int = 0
    reranked: bool = False
    dense_error: str | None = None
    rerank_error: str | None = None
    degradations: list[str] = Field(default_factory=list)
    items: list[RetrievalItem]
