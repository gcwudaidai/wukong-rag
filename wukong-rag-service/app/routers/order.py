"""工单接口：列表、创建、详情、状态流转、评论与事件。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.deps import get_current_user
from app.schemas.order import (
    OrderAssigneeDTO,
    OrderCommentCreate,
    OrderCommentDTO,
    OrderCreate,
    OrderDTO,
    OrderEventDTO,
    OrderPageDTO,
    OrderStatusUpdate,
)
from app.service import order_service
from app.service.order_service import OrderNotFoundError

router = APIRouter(prefix="/orders", tags=["工单"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工单不存在")


@router.get("/assignees", response_model=list[OrderAssigneeDTO], summary="处理人列表")
def list_assignees(_user: dict = Depends(get_current_user)) -> list[dict]:
    return order_service.list_assignees()


@router.get("", response_model=OrderPageDTO, summary="工单列表")
def list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    _user: dict = Depends(get_current_user),
) -> dict:
    return order_service.list_orders(
        status=status_filter,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=OrderDTO, status_code=status.HTTP_201_CREATED, summary="创建工单")
def create_order(
    payload: OrderCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        return order_service.create_order(payload.model_dump(), user)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{order_id}", response_model=OrderDTO, summary="工单详情")
def get_order(order_id: str, _user: dict = Depends(get_current_user)) -> dict:
    try:
        return order_service.get_order(order_id)
    except OrderNotFoundError as exc:
        raise _not_found() from exc


@router.patch("/{order_id}/status", response_model=OrderDTO, summary="流转工单状态")
def update_status(
    order_id: str,
    payload: OrderStatusUpdate,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        return order_service.update_status(order_id, payload.status, user)
    except OrderNotFoundError as exc:
        raise _not_found() from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/{order_id}/status",
    response_model=OrderDTO,
    include_in_schema=False,
    summary="流转工单状态（兼容旧前端）",
)
def update_status_compat(
    order_id: str,
    payload: OrderStatusUpdate,
    user: dict = Depends(get_current_user),
) -> dict:
    return update_status(order_id, payload, user)


@router.post(
    "/{order_id}/comments",
    response_model=OrderCommentDTO,
    status_code=status.HTTP_201_CREATED,
    summary="添加工单评论",
)
def add_comment(
    order_id: str,
    payload: OrderCommentCreate,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        return order_service.add_comment(order_id, payload.content, user)
    except OrderNotFoundError as exc:
        raise _not_found() from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/{order_id}/events",
    response_model=list[OrderEventDTO],
    summary="工单事件时间线",
)
def list_events(order_id: str, _user: dict = Depends(get_current_user)) -> list[dict]:
    try:
        return order_service.list_events(order_id)
    except OrderNotFoundError as exc:
        raise _not_found() from exc
