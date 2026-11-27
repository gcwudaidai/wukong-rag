"""v1 路由汇总：基础路由 + 业务路由。"""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.files import router as files_router
from app.api.v1.knowledge_bases import router as knowledge_bases_router
from app.api.v1.query import router as query_router
from app.api.v1.search import router as search_router
from app.api.v1.uploads import router as uploads_router
from app.core.config import settings

router = APIRouter()


@router.get("/health", tags=["system"], summary="健康检查")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "env": settings.app_env,
    }

#把子路由合并进来，相当于把各个模块的接口挂载在一起
router.include_router(auth_router)
router.include_router(knowledge_bases_router)
router.include_router(uploads_router)
router.include_router(files_router)
router.include_router(search_router)
router.include_router(query_router)
