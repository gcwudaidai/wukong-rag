"""FastAPI 应用入口。

启动方式（在 wukong-rag20 环境中）：
    uvicorn app.main:app --reload
或：
    python -m app.main
"""

from contextlib import asynccontextmanager#注册生命周期钩子
from datetime import datetime, timezone#审计记录时间
import threading#异步写审计日志
import time#耗时
from typing import AsyncIterator#类型标注

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware#跨域
from starlette.responses import Response#中间件返回类型

from app.api.routes import router as api_router
from app.core.config import settings
from app.core.tracing import start_trace
from app.datas.chart_cache import close_cache
from app.datas.metadata_store import init_metadata_db
from app.datas.mongo import close_db, init_db
from app.routers.admin import router as admin_router
from app.routers.audit import router as audit_router
from app.routers.chart import router as chart_router
from app.routers.chat_sessions import router as chat_sessions_router
from app.routers.eval import router as eval_router
from app.routers.intent import router as intent_router
from app.routers.legal import router as legal_router
from app.routers.observability import router as observability_router
from app.routers.order import router as order_router
from app.service.audit import record_request, resolve_request_user


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动 / 关闭钩子。"""
    init_db()  # 启动：MongoDB 建索引
    init_metadata_db()  # 启动：PostgreSQL 建表

    # 旧 Milvus 集合没有 ACL 字段时，重建并按 PG 切片重新索引。
    from app.service.indexer import rebuild_collection_for_acl, rebuild_es_index

    try:
        rebuild_collection_for_acl()
    except Exception as exc:  # noqa: BLE001 - 向量库不可用不应阻塞 API 启动
        import logging

        logging.getLogger(__name__).warning("Milvus ACL migration skipped: %s", exc)

    if settings.es_enabled:
        try:
            from app.datas import es_store

            stats = es_store.index_stats()
            if stats.get("count", 0) == 0:
                rebuild_es_index()
        except Exception as exc:  # noqa: BLE001 - ES 不可用不应阻塞 API 启动
            import logging

            logging.getLogger(__name__).warning("Elasticsearch startup rebuild skipped: %s", exc)

    yield  # ← 服务运行期
    close_cache()  # 关闭：释放 Redis 连接
    close_db()  # 关闭：释放 Mongo 连接


app = FastAPI(
    title=settings.app_name,  # 服务名，来自 .env
    version=settings.app_version,  # 版本号
    description="悟空 RAG 后端服务",
    lifespan=lifespan,  # 绑定上面的生命周期
)

# 跨域：允许前端开发服务器（Vite）访问
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,  # 允许的源列表，来自 .env
    allow_credentials=True,  # 允许携带凭据（cookie / Authorization 头）
    allow_methods=["*"],  # 允许所有 HTTP 方法
    allow_headers=["*"],  # 允许所有请求头（含前端自定义的 token 头）
    expose_headers=["X-Trace-ID", "X-Cache-Layer"],
)

# 审计：记录携带合法 token 的请求；写入失败不影响响应。
#这段代码是在记录谁访问了你的系统、从哪个 IP 访问，以及访问接口花了多长时间。
@app.middleware("http")#这是 FastAPI 提供的中间件注册装饰器。
async def audit_middleware(request: Request, call_next) -> Response:
    started_at = datetime.now(timezone.utc)  # 记录请求开始时刻（UTC）
    started = time.perf_counter()  # 高精度计时器起点
    trace = start_trace(request.headers.get("x-trace-id"))
    request.state.trace_id = trace.trace_id
    response = await call_next(request)  # ① 放行：让请求真正走到路由处理
    response.headers["X-Trace-ID"] = trace.trace_id
    response.headers["Vary"] = "Authorization, token"
    public_info = request.url.path in {"/api/health", "/api/public/info"}
    if public_info and request.method == "GET":
        # L2/L3：只有明确无敏感数据的公共信息允许 CDN / 浏览器缓存。
        max_age = 300 if request.url.path == "/api/public/info" else 5
        response.headers["Cache-Control"] = (
            f"public, max-age={max_age}, stale-while-revalidate={max_age * 2}"
        )
        response.headers["CDN-Cache-Control"] = f"public, max-age={max_age}"
    else:
        # L1：业务数据一律私有；即使 CDN 误配也不能缓存。
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["CDN-Cache-Control"] = "no-store"
    user = resolve_request_user(request)  # ② 处理完后，识别"是谁发的请求"
    if user:  # ③ 只有登录用户才记录
        duration_ms = (time.perf_counter() - started) * 1000 #接口请求用了多长时间ms
        forwarded = request.headers.get("x-forwarded-for", "")#获取用户真实 IP
        ip = forwarded.split(",")[0].strip() or (request.client.host if request.client else "")
        threading.Thread(
            target=record_request,            # ④ 后台线程写 Mongo audit_logs
            kwargs={
                "user": user,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "ip": ip,
                "created_at": started_at,
                "trace_id": trace.trace_id,
            },
            name="audit-log",
            daemon=True,
        ).start()
    return response


@app.get(f"{settings.api_prefix}/public/info", tags=["公共"], summary="公共配置信息（可 CDN 缓存）")
def public_info() -> dict:
    """无敏感数据的公共信息；允许 CDN 与浏览器缓存。"""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "features": {
            "hybrid_search": True,
            "rerank": settings.rerank_enabled,
            "semantic_cache": settings.semantic_cache_enabled,
        },
    }


# 业务路由统一挂载在 /api 前缀下
app.include_router(api_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)
app.include_router(chart_router, prefix=settings.api_prefix)
app.include_router(chat_sessions_router, prefix=settings.api_prefix)
app.include_router(order_router, prefix=settings.api_prefix)
app.include_router(audit_router, prefix=settings.api_prefix)
app.include_router(eval_router, prefix=settings.api_prefix)
app.include_router(intent_router, prefix=settings.api_prefix)
app.include_router(legal_router, prefix=settings.api_prefix)
app.include_router(observability_router, prefix=settings.api_prefix)


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": f"{settings.api_prefix}/health",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
