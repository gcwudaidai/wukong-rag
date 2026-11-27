"""可观测看板：缓存命中、降级分布、延迟与 SLA 告警。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.deps import get_current_user
from app.service import observability

router = APIRouter(prefix="/observability", tags=["可观测"])


@router.get("/summary", summary="质量看板指标")
def get_summary(
    hours: int = Query(default=24, ge=1, le=24 * 30),
    user: dict = Depends(get_current_user),
) -> dict:
    if "admin" not in (user.get("roles") or []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return observability.summary(hours=hours)
