"""RAG 问答接口模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RAGQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    top_k: int = Field(default=8, ge=1, le=20)


class RAGCitation(BaseModel):
    id: str = ""
    doc_id: str = ""
    file_name: str = ""
    chunk_index: int = 1
    title: str = ""
    page: int = 1
    source: str = "document_upload"
    security_level: str = "internal"
    score: float = 0.0
    dense_score: float = 0.0
    rerank_score: float | None = None


class RAGQueryResponse(BaseModel):
    question: str
    department_id: str
    answer: str
    citations: list[RAGCitation] = Field(default_factory=list)
    rewritten_question: str = ""
    rewrite_count: int = 0
    retrieved_count: int = 0
    used_chunks: int = 0
    complexity: float = 0.0
    model: str = ""
    requested_model: str = ""
    route_reason: str = ""
    token_usage: dict[str, Any] = Field(default_factory=dict)
    cost: float = 0.0
    degradations: list[str] = Field(default_factory=list)
    fallback: bool = False
    trace_id: str = ""
    spans: list[dict[str, Any]] = Field(default_factory=list)
    trace_total_ms: float = 0.0
    error: str = ""
