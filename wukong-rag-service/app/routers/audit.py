"""审计日志查询接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.v1.deps import get_current_user
from app.service import audit

router = APIRouter(prefix="/audit", tags=["审计"])


@router.get("/logs", summary="审计日志分页查询")
def list_logs(
    action: str | None = Query(default=None, description="动作/路径/方法关键字"),
    actor: str | None = Query(default=None, description="操作者关键字"),
    start_date: str | None = Query(default=None, description="开始日期 YYYY-MM-DD"),
    end_date: str | None = Query(default=None, description="结束日期 YYYY-MM-DD"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    _user: dict = Depends(get_current_user),
) -> dict:
    return audit.query_logs(
        action=action,
        actor=actor,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )


@router.get("/stats", summary="审计日志统计（动作/天/路径）")
def audit_stats(
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    _user: dict = Depends(get_current_user),
) -> dict:
    return audit.stats(
        action=action,
        actor=actor,
        start_date=start_date,
        end_date=end_date,
    )
