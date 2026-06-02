"""Master Node - FastAPI 应用入口.

负责 API 交互、资产管理、任务调度、Worker 容器管理。
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import redis.asyncio as redis

from master.core.config import settings
from master.core.database import async_session_maker, init_database, close_database
from master.core.logging import setup_logging, log
from master.core.redis_pool import check_redis_persistence


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """应用生命周期管理.

    启动时：初始化日志、创建数据库表、连接 Redis
    关闭时：关闭数据库连接池、断开 Redis
    """
    # === 启动阶段 ===
    setup_logging(level=settings.log_level)
    log.info(f"Starting {settings.app_name}...")

    # 初始化数据库
    await init_database()
    log.info("Database initialized.")

    # Redis 持久化校验（启动早期强制检查）
    try:
        await check_redis_persistence()
        log.info("Redis persistence check passed.")
    except Exception as exc:
        log.error(f"Redis persistence check failed: {exc}")
        raise

    # 启动定时调度器
    from master.services.cursor_token_scheduler import start_scheduler as start_token_scheduler
    from master.services.pool_replenishment_scheduler import start_scheduler as start_replenish_scheduler
    from master.services.zombie_cleaner import start_scheduler as start_zombie_cleaner
    from master.services.zombie_lease_cleaner import start_scheduler as start_zombie_lease_cleaner
    from master.services.pool_health_snapshot_scheduler import start_scheduler as start_health_snapshot
    from master.services.task_result_consumer import start_consumer as start_task_result_consumer
    from master.services.webhook_scheduler import start_scheduler as start_webhook_scheduler
    from master.services.proxy_health_scheduler import start_scheduler as start_proxy_health_scheduler
    start_token_scheduler()
    start_replenish_scheduler()
    start_zombie_cleaner()
    start_zombie_lease_cleaner()  # 方案A：租约僵尸清理
    start_health_snapshot()
    start_task_result_consumer()
    start_webhook_scheduler()  # Webhook 重试队列处理
    start_proxy_health_scheduler()  # 代理池健康检测
    log.info("All schedulers started.")

    yield

    # === 关闭阶段 ===
    log.info("Shutting down...")

    # 停止定时调度器
    from master.services.cursor_token_scheduler import stop_scheduler as stop_token_scheduler
    from master.services.pool_replenishment_scheduler import stop_scheduler as stop_replenish_scheduler
    from master.services.zombie_cleaner import stop_scheduler as stop_zombie_cleaner
    from master.services.zombie_lease_cleaner import stop_scheduler as stop_zombie_lease_cleaner
    from master.services.pool_health_snapshot_scheduler import stop_scheduler as stop_health_snapshot
    from master.services.task_result_consumer import stop_consumer as stop_task_result_consumer
    from master.services.webhook_scheduler import stop_scheduler as stop_webhook_scheduler
    from master.services.proxy_health_scheduler import stop_scheduler as stop_proxy_health_scheduler
    stop_task_result_consumer()
    stop_token_scheduler()
    stop_replenish_scheduler()
    stop_zombie_cleaner()
    stop_zombie_lease_cleaner()  # 方案A：租约僵尸清理
    stop_health_snapshot()
    stop_webhook_scheduler()  # Webhook 重试队列处理
    stop_proxy_health_scheduler()  # 代理池健康检测
    log.info("All schedulers stopped.")

    await close_database()
    log.info("Database connections closed.")


# 创建 FastAPI 应用实例
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Cursor AI 自动注册与分发中台 API",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# 配置 CORS
allowed_origins = [
    origin.strip()
    for origin in getattr(settings, "cors_origins", "").split(",")
    if origin.strip()
]

if not allowed_origins:
    allowed_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# 健康检查路由（含双平台账号池统计）
# ==========================================
class PoolStatsDetail(BaseModel):
    """单个平台的账号池统计。"""

    total: int = 0
    healthy: int = 0
    rate_limited: int = 0
    exhausted: int = 0
    avg_health_score: float = 0.0


class HealthDetail(BaseModel):
    """健康检查响应（含双平台统计）。"""

    status: str
    app: str
    cursor: PoolStatsDetail
    windsurf: PoolStatsDetail


@app.get("/health", response_model=HealthDetail, tags=["Health"])
async def health_check() -> HealthDetail:
    """健康检查接口.

    返回服务状态及双平台账号池统计（cursor / windsurf）。

    Returns:
        HealthDetail: 包含双平台统计的完整健康状态
    """
    from master.services.cursor_pool_manager import CursorPoolManager
    from master.services.windsurf_pool_manager import WindsurfPoolManager

    async with async_session_maker() as db:
        redis_client = redis.from_url(
            settings.redis.url,
            decode_responses=False,
            encoding="utf-8",
        )
        try:
            cursor_stats: dict = {"total": 0, "healthy": 0, "rate_limited": 0, "exhausted": 0, "avg_health_score": 0.0}
            windsurf_stats: dict = {"total": 0, "healthy": 0, "banned": 0, "avg_health_score": 0.0}

            try:
                cursor_mgr = CursorPoolManager(session=db, redis_client=redis_client)
                cursor_stats = await cursor_mgr.get_pool_stats()
            except Exception as e:
                log.warning(f"Failed to get cursor pool stats: {e}")

            try:
                windsurf_mgr = WindsurfPoolManager(session=db, redis_client=redis_client)
                windsurf_stats = await windsurf_mgr.get_pool_stats()
            except Exception as e:
                log.warning(f"Failed to get windsurf pool stats: {e}")

            return HealthDetail(
                status="healthy",
                app=settings.app_name,
                cursor=PoolStatsDetail(
                    total=cursor_stats.get("total", 0),
                    healthy=cursor_stats.get("healthy", 0),
                    rate_limited=cursor_stats.get("rate_limited", 0),
                    exhausted=cursor_stats.get("exhausted", 0),
                    avg_health_score=cursor_stats.get("avg_health_score", 0.0),
                ),
                windsurf=PoolStatsDetail(
                    total=windsurf_stats.get("total", 0),
                    healthy=windsurf_stats.get("healthy", 0),
                    rate_limited=windsurf_stats.get("banned", 0),
                    exhausted=windsurf_stats.get("banned", 0),
                    avg_health_score=windsurf_stats.get("avg_health_score", 0.0),
                ),
            )
        finally:
            await redis_client.aclose()


# ==========================================
# API 路由挂载
# ==========================================
from master.api import (
    accounts_router,
    admin_router,
    cards_router,
    callback_router,
    email_assets_router,
    monitor_router,
    platforms_router,
    pool_router,
    pool_checkout_router,
    pool_config_router,
    proxies_router,
    tasks_ops_router,
    tasks_router,
)

app.include_router(platforms_router, prefix="/api/v1", tags=["Platforms"])
app.include_router(tasks_router, prefix="/api/v1", tags=["Tasks"])
app.include_router(tasks_ops_router, prefix="/api/v1", tags=["Tasks"])
app.include_router(accounts_router, prefix="/api/v1", tags=["Accounts"])
app.include_router(pool_router, prefix="/api/v1", tags=["Pools"])
app.include_router(pool_config_router, prefix="/api/v1", tags=["Pool Config"])
app.include_router(cards_router, prefix="/api/v1", tags=["Cards"])
app.include_router(email_assets_router, prefix="/api/v1", tags=["Email Assets"])
app.include_router(monitor_router, prefix="/api/v1", tags=["Monitor"])
app.include_router(proxies_router, prefix="/api/v1", tags=["Proxies"])
if admin_router is not None:
    app.include_router(admin_router, prefix="/api/v1", tags=["Admin"])
app.include_router(callback_router, prefix="/internal", tags=["Internal"])
# 方案A：Checkout/Checkin API（内部接口，供渠道服务调用）
app.include_router(pool_checkout_router, prefix="/internal", tags=["Internal Pool"])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "master.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
