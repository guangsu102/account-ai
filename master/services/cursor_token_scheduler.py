"""Cursor Token 刷新定时任务调度器.

每隔固定间隔执行：
1. 扫描即将过期的 Token（提前 4 小时），触发 Worker 容器重新登录刷新
2. 从 Cursor API 同步账号实际余额（GetCurrentPeriodUsage）
3. 检查账号过期/耗尽状态，触发剔除

依赖 Redis 定时任务调度（通过 arq 或 APScheduler）。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import redis.asyncio as redis
from sqlalchemy import select, update
from tenacity import retry, wait_exponential, stop_after_attempt

from master.core.config import settings
from master.core.database import async_session_maker
from master.core.docker_scheduler import get_scheduler
from master.core.logging import log
from master.models.cursor_account_pool import CursorAccountPool
from master.models.enums import AccountStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


# =============================================================================
# 常量
# =============================================================================

CURSOR_PLATFORM_KEY = "cursor"
TOKEN_REFRESH_BUFFER_HOURS = 4  # 提前 4 小时触发刷新
TOKEN_REFRESH_LOCK_TTL = 300  # 刷新任务分布式锁 TTL（秒）
MAX_REFRESH_RETRIES = 3  # 最大重试次数
REFRESH_RETRY_QUEUE = "master:refresh_retry_queue"  # 刷新重试队列


# =============================================================================
# Redis 锁
# =============================================================================


async def _acquire_scheduler_lock(redis_client: redis.Redis, lock_name: str) -> bool:
    """尝试获取调度器分布式锁。"""
    key = f"scheduler:lock:{lock_name}"
    acquired = await redis_client.set(key, "1", nx=True, ex=TOKEN_REFRESH_LOCK_TTL)
    return bool(acquired)


# =============================================================================
# Token 刷新核心逻辑
# =============================================================================


async def _refresh_single_token(
    session: "AsyncSession",
    pool: CursorAccountPool,
    redis_client: redis.Redis,
) -> bool:
    """刷新单个账号的 Token。

    通过 Docker SDK 启动 Worker 容器执行 REFRESH_TOKEN 任务，
    容器自动登录账号并从 SQLite 提取新 Token。

    Args:
        session: 数据库会话
        pool: 账号池记录
        redis_client: Redis 客户端（用于锁管理和重试队列）

    Returns:
        True 刷新成功，False 失败
    """
    import json

    try:
        account = pool.account
        if not account:
            log.warning(f"[TokenRefresh] pool_id={pool.id}: 关联 account 不存在，跳过")
            return False

        log.info(
            f"[TokenRefresh] 开始刷新 pool_id={pool.id} "
            f"(machine_id={pool.machine_id}, email={account.email})"
        )

        refreshed_pool = await get_scheduler().refresh_cursor_token(
            account_id=pool.account_id,
            email=account.email,
            password=None,
        )

        if refreshed_pool:
            pool.token_imported_at = refreshed_pool.token_imported_at
            pool.token_expires_at = refreshed_pool.token_expires_at
            # 显式持久化刷新结果
            await session.commit()
            log.info(
                f"[TokenRefresh] 刷新成功并持久化 pool_id={pool.id}, "
                f"新 expires_at={pool.token_expires_at}"
            )
            # 清除可能存在的重试记录
            await redis_client.hdel(f"master:refresh_retry:{pool.id}", "retry_count")
            return True
        else:
            log.error(f"[TokenRefresh] 刷新失败 pool_id={pool.id}")
            # 加入重试队列
            await _enqueue_refresh_retry(redis_client, pool.id)
            return False

    except Exception as e:
        log.error(f"[TokenRefresh] 刷新异常 pool_id={pool.id}: {e}")
        # 加入重试队列
        await _enqueue_refresh_retry(redis_client, pool.id)
        return False


async def _enqueue_refresh_retry(
    redis_client: redis.Redis,
    pool_id: int,
) -> None:
    """将刷新失败的账号加入重试队列。

    Args:
        redis_client: Redis 客户端
        pool_id: 账号池 ID
    """
    import json

    retry_key = f"master:refresh_retry:{pool_id}"

    # 获取当前重试次数
    retry_data = await redis_client.get(retry_key)
    if retry_data:
        data = json.loads(retry_data)
        retry_count = data.get("retry_count", 0) + 1
    else:
        retry_count = 1

    if retry_count > MAX_REFRESH_RETRIES:
        log.warning(
            f"[TokenRefresh] pool_id={pool_id} 超过最大重试次数 {MAX_REFRESH_RETRIES}，"
            f"将等待下次定时扫描"
        )
        return

    # 存储重试信息
    await redis_client.setex(
        retry_key,
        3600,  # 1 小时过期
        json.dumps({
            "pool_id": pool_id,
            "retry_count": retry_count,
            "last_retry_at": datetime.now(UTC).isoformat(),
        }),
    )

    # 加入重试队列（延迟处理）
    await redis_client.rpush(
        REFRESH_RETRY_QUEUE,
        json.dumps({
            "pool_id": pool_id,
            "retry_count": retry_count,
            "scheduled_at": datetime.now(UTC).isoformat(),
        }),
    )

    log.info(
        f"[TokenRefresh] pool_id={pool_id} 已加入重试队列 "
        f"(第 {retry_count}/{MAX_REFRESH_RETRIES} 次)"
    )


async def process_refresh_retry_queue(
    session: "AsyncSession",
    redis_client: redis.Redis,
) -> int:
    """处理刷新重试队列。

    Returns:
        成功重试的数量
    """
    import json

    manager = _build_manager(session, redis_client)
    retried_count = 0

    # 批量取出队列中的重试任务
    while True:
        task_data = await redis_client.lpop(REFRESH_RETRY_QUEUE)
        if not task_data:
            break

        try:
            data = json.loads(task_data)
            pool_id = data["pool_id"]

            pool = await session.get(CursorAccountPool, pool_id)
            if not pool:
                log.warning(f"[TokenRefreshRetry] pool_id={pool_id} 不存在，跳过")
                continue

            # 检查是否仍然需要刷新
            if pool.token_expires_at and pool.token_expires_at > datetime.now(UTC):
                log.info(f"[TokenRefreshRetry] pool_id={pool_id} Token 已有效，跳过重试")
                continue

            if await _refresh_single_token(session, pool, redis_client):
                retried_count += 1

        except Exception as e:
            log.error(f"[TokenRefreshRetry] 处理重试任务失败: {e}")

    return retried_count


@retry(wait=wait_exponential(min=2, max=30), stop=stop_after_attempt(3))
async def _sync_credit_from_api(session: "AsyncSession", pool: CursorAccountPool) -> int | None:
    """从渠道服务同步账号实时余额。

    通过调用渠道服务的余额查询 API 获取当月实际消耗，
    据此校正 credit_remaining。

    注意：协议层已移除，余额同步由渠道服务负责。
    当前系统仅作为备用方案，优先依赖渠道服务主动推送。

    Args:
        session: 数据库会话
        pool: 账号池记录

    Returns:
        同步后的 credit_remaining（失败返回 None）
    """
    import httpx

    try:
        account = pool.account
        if not account:
            return None

        # 调用渠道服务的余额查询 API
        channel_service_url = settings.channel_service_url
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{channel_service_url}/internal/account/{pool.account_id}/usage",
                headers={
                    "X-API-Key": settings.api_key,
                    "X-Machine-ID": pool.machine_id or "",
                },
            )

            if response.status_code == 200:
                data = response.json()
                api_credit_remaining = data.get("credit_remaining")

                if api_credit_remaining is not None:
                    pool.credit_remaining = api_credit_remaining
                    await session.commit()
                    log.info(
                        f"[CreditSync] pool_id={pool.id}: 渠道服务余额同步 {api_credit_remaining} 美分"
                    )
                    return api_credit_remaining
            else:
                log.warning(
                    f"[CreditSync] pool_id={pool.id}: 渠道服务返回 {response.status_code}"
                )
                return None

    except httpx.TimeoutException:
        log.warning(f"[CreditSync] pool_id={pool.id}: 渠道服务超时")
        return None
    except Exception as e:
        log.warning(f"[CreditSync] pool_id={pool.id}: 同步失败 {e}")
        return None


# =============================================================================
# 定时任务入口
# =============================================================================


async def run_token_scheduler_cycle() -> dict:
    """执行一个完整的 Token 刷新调度周期。

    Returns:
        包含本次执行统计的字典
    """
    redis_client = redis.from_url(settings.redis.url, decode_responses=True)
    try:
        if not await _acquire_scheduler_lock(redis_client, "token_refresh"):
            log.debug("[TokenScheduler] 已有其他实例在执行，跳过本轮")
            return {"skipped": True}

        async with async_session_maker() as session:
            manager = _build_manager(session, redis_client)

            # 1. 扫描即将过期 Token
            expiring = await manager.get_tokens_near_expiry(buffer_hours=TOKEN_REFRESH_BUFFER_HOURS)
            refreshed_count = 0
            for pool in expiring:
                if await _refresh_single_token(session, pool, redis_client):
                    refreshed_count += 1

            # 2. 处理刷新重试队列
            retry_success_count = await process_refresh_retry_queue(session, redis_client)

            # 3. 同步账号余额（每小时一次，随机分散避免集中）
            sync_candidates = await manager.get_credit_sync_candidates()
            synced_count = 0
            for pool in sync_candidates:
                if await _sync_credit_from_api(session, pool):
                    synced_count += 1

            # 4. 剔除过期/耗尽账号
            ejected = await manager.check_expiration()

            await session.commit()

            stats = {
                "expiring_tokens": len(expiring),
                "refreshed_count": refreshed_count,
                "retry_success_count": retry_success_count,
                "credit_sync_candidates": len(sync_candidates),
                "synced_count": synced_count,
                "ejected_count": len(ejected),
                "ejected_ids": ejected,
                "timestamp": datetime.now(UTC).isoformat(),
            }
            log.info(f"[TokenScheduler] 执行完成: {stats}")
            return stats

    finally:
        await redis_client.close()


def _build_manager(session: "AsyncSession", redis_client: redis.Redis):
    """延迟构建 CursorPoolManager（避免循环导入）。"""
    from master.services.cursor_pool_manager import CursorPoolManager

    return CursorPoolManager(session=session, redis_client=redis_client)


# =============================================================================
# APScheduler 调度器（可挂载到应用 lifespan）
# =============================================================================

_scheduler: "BackgroundScheduler | None" = None


def start_scheduler() -> None:
    """启动后台调度器（Token 刷新 + 过期检查）。

    在 FastAPI 应用 lifespan 启动阶段调用。
    """
    global _scheduler
    if _scheduler is not None:
        return

    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        log.warning(
            "[TokenScheduler] APScheduler 未安装，跳过定时任务注册。"
            "请使用 `pip install apscheduler` 启用定时调度。"
        )
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        run_token_scheduler_cycle,
        IntervalTrigger(hours=1),
        id="cursor_token_refresh",
        name="Cursor Token 刷新 + 余额同步 + 过期检查",
        replace_existing=True,
    )
    _scheduler.start()
    log.info("[TokenScheduler] 后台调度器已启动（每小时执行）")


def stop_scheduler() -> None:
    """停止后台调度器。"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("[TokenScheduler] 后台调度器已停止")
