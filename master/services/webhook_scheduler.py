"""Webhook 重试队列定时调度器.

定时处理 Webhook 重试队列，确保失败的 Webhook 能够被重试。

调度策略：
- 每 60 秒执行一次
- 处理 Redis 队列中的待重试 Webhook
- 超过重试上限的记录失败日志
"""

from __future__ import annotations

from datetime import UTC, datetime

import redis.asyncio as redis
from loguru import logger as log

from master.core.config import settings
from master.core.database import async_session_maker


# =============================================================================
# 常量
# =============================================================================

WEBHOOK_RETRY_INTERVAL_SECONDS = 60  # 重试队列处理间隔


# =============================================================================
# 定时任务入口
# =============================================================================


async def run_webhook_retry_cycle() -> dict:
    """执行一个完整的 Webhook 重试周期.

    Returns:
        包含本次执行统计的字典
    """
    redis_client = redis.from_url(settings.redis.url, decode_responses=True)

    try:
        async with async_session_maker() as session:
            from master.services.webhook_service import WebhookService

            service = WebhookService(session, redis_client)
            success_count = await service.process_retry_queue()

            stats = {
                "success_count": success_count,
                "timestamp": datetime.now(UTC).isoformat(),
            }

            if success_count > 0:
                log.info(f"[WebhookScheduler] 重试完成: {stats}")

            return stats

    except Exception as e:
        log.error(f"[WebhookScheduler] 执行失败: {e}")
        return {"error": str(e)}

    finally:
        await redis_client.close()


# =============================================================================
# APScheduler 调度器
# =============================================================================

_scheduler: "BackgroundScheduler | None" = None


def start_scheduler() -> None:
    """启动 Webhook 重试调度器."""
    global _scheduler
    if _scheduler is not None:
        return

    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        log.warning(
            "[WebhookScheduler] APScheduler 未安装，跳过定时任务注册。"
            "请使用 `pip install apscheduler` 启用定时调度。"
        )
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        run_webhook_retry_cycle,
        IntervalTrigger(seconds=WEBHOOK_RETRY_INTERVAL_SECONDS),
        id="webhook_retry",
        name="Webhook 重试队列处理",
        replace_existing=True,
    )
    _scheduler.start()
    log.info(f"[WebhookScheduler] 后台调度器已启动（每 {WEBHOOK_RETRY_INTERVAL_SECONDS} 秒执行）")


def stop_scheduler() -> None:
    """停止 Webhook 重试调度器。"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("[WebhookScheduler] 后台调度器已停止")