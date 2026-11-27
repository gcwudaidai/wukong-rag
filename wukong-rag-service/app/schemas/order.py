"""工单接口的请求/响应模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

OrderStatus = Literal["pending", "processing", "resolved", "closed"]
OrderPriority = Literal["low", "medium", "high", "urgent"]
OrderEventType = Literal["created", "status", "reopened", "comment", "assignee"]


class OrderCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    priority: OrderPriority = "medium"
    assignee_id: str = Field(
        min_length=1,
        max_length=64,
        validation_alias=AliasChoices("assignee_id", "assigneeId"),
    )

    @field_validator("title", "description")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return value.strip()


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderCommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("评论内容不能为空")
        return text


class OrderDTO(BaseModel):
    id: str
    code: str
    title: str
    description: str
    status: OrderStatus
    priority: OrderPriority
    assigneeId: str
    assigneeName: str
    reporter: str
    createdAt: str
    updatedAt: str


class OrderCommentDTO(BaseModel):
    id: str
    orderId: str
    author: str
    content: str
    createdAt: str


class OrderEventDTO(BaseModel):
    id: str
    orderId: str
    type: OrderEventType
    from_status: OrderStatus | None = Field(default=None, alias="from")
    to_status: OrderStatus | None = Field(default=None, alias="to")
    actor: str
    content: str | None = None
    createdAt: str

    model_config = {"populate_by_name": True}


class OrderAssigneeDTO(BaseModel):
    id: str
    name: str


class OrderCountsDTO(BaseModel):
    all: int = 0
    pending: int = 0
    processing: int = 0
    resolved: int = 0
    closed: int = 0


class OrderPageDTO(BaseModel):
    total: int
    items: list[OrderDTO]
    counts: OrderCountsDTO
