"""代理池健康检测定时调度器.

定时检测代理池中的代理可用性，自动禁用低成功率代理。

调度策略：
- 每小时执行一次
- 批量检测活跃代理
- 自动禁用成功率低于阈值的代理
"""

from __future__ import annotations

from datetime import UTC, datetime

from loguru import logger as log

from master.core.config import settings
from master.core.database import async_session_maker


# =============================================================================
# 常量
# =============================================================================

PROXY_HEALTH_CHECK_INTERVAL_HOURS = 1  # 健康检测间隔（小时）
PROXY_BATCH_CHECK_LIMIT = 50  # 每次批量检测数量


# =============================================================================
# 定时任务入口
# =============================================================================


async def run_proxy_health_check_cycle() -> dict:
    """执行一个完整的代理健康检测周期.

    Returns:
        包含本次执行统计的字典
    """
    async with async_session_maker() as session:
        from master.services.proxy_service import ProxyService

        service = ProxyService(session)
        stats = await service.batch_check_health(limit=PROXY_BATCH_CHECK_LIMIT)

        await session.commit()

        stats["timestamp"] = datetime.now(UTC).isoformat()

        if stats["total"] > 0:
            log.info(
                f"[ProxyHealthScheduler] 健康检测完成: "
                f"total={stats['total']}, healthy={stats['healthy']}, unhealthy={stats['unhealthy']}"
            )

        return stats


# =============================================================================
# APScheduler 调度器
# =============================================================================

_scheduler: "BackgroundScheduler | None" = None


def start_scheduler() -> None:
    """启动代理健康检测调度器。"""
    global _scheduler
    if _scheduler is not None:
        return

    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        log.warning(
            "[ProxyHealthScheduler] APScheduler 未安装，跳过定时任务注册。"
            "请使用 `pip install apscheduler` 启用定时调度。"
        )
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        run_proxy_health_check_cycle,
        IntervalTrigger(hours=PROXY_HEALTH_CHECK_INTERVAL_HOURS),
        id="proxy_health_check",
        name="代理池健康检测",
        replace_existing=True,
    )
    _scheduler.start()
    log.info(
        f"[ProxyHealthScheduler] 后台调度器已启动"
        f"（每 {PROXY_HEALTH_CHECK_INTERVAL_HOURS} 小时执行）"
    )


def stop_scheduler() -> None:
    """停止代理健康检测调度器。"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("[ProxyHealthScheduler] 后台调度器已停止")