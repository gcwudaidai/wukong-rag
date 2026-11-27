"""流式问答与会话接口的请求/响应模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ChartRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    department_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    knowledge_base_id: str | None = Field(default=None, max_length=64)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("问题不能为空")
        return text


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=80)


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("消息内容不能为空")
        return text


class ChatCitation(BaseModel):
    id: str = ""
    title: str
    chunkNo: int | None = None
    score: float | None = None
    # 展示用指标：cosine 语义相似度 / rerank 精排相关度；score 仍是排序分
    similarity: float | None = None
    rerank_score: float | None = None
    scoreType: str | None = None
    page: int | None = None
    source: str | None = None
    security_level: str | None = None


class ChatMessageOut(BaseModel):
    id: str
    sessionId: str
    role: Literal["user", "assistant", "system"]
    content: str
    createdAt: str
    citations: list[ChatCitation] = Field(default_factory=list)


class ChatSessionOut(BaseModel):
    id: str
    title: str
    createdAt: str
    updatedAt: str


class DeleteSessionOut(BaseModel):
    deleted: bool = True
    id: str


class StreamDone(BaseModel):
    """SSE done 事件的结构说明（仅文档使用）。"""

    type: Literal["done"] = "done"
    session_id: str
    message_id: str | None = None
    cached: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)
