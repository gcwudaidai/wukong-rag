"""API 路由汇总：按版本挂载各版本的 router。

当前只有 v1，挂载在 `/api` 下，保持与前端既有契约一致
（前端 baseURL 为 `/api`，调用 `/auth/login` 等）。

未来新增 v2 时，在 `app/api/v2/` 实现后按下面的方式挂载即可，
例如：
    from app.api.v2.routes import router as v2_router
    router.include_router(v2_router, prefix="/v2")
"""

from fastapi import APIRouter

from app.api.v1.routes import router as v1_router

router = APIRouter()

# v1：默认版本，路径为 /api/...
router.include_router(v1_router)
