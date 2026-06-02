"""自动账号池补充调度器 (PoolReplenishmentScheduler).

Phase 9: 自动账号池补充

核心职责：
  - 每 30s 全局轮询，通过 APScheduler 驱动（与 Arq Worker 解耦）
  - 按平台独立计算补号间隔（pool_interval_seconds），不依赖全局 Cron 频率
  - 使用 Redis 分布式锁防止多 Master 实例并发触发同一平台补号
  - 冷却期 Redis Key 防止重复触发
  - 调用 _dispatch_replenish_tasks 将补号任务写入 Redis 队列

依赖：
  - Phase 3（状态机 + 凭证提取）
  - Phase 4（Docker 调度 + Redis 队列）
  - Phase 7（平台池配置 CRUD）
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.core.database import async_session_maker
from master.core.logging import log
from master.core.redis_pool import pool
from master.models.platform_config import PlatformConfig
from master.services.pool_size_service import PoolSizeService

# =============================================================================
# 常量
# =============================================================================

REPLENISH_LOCK_PREFIX = "replenish:lock"  # 分布式锁 key 前缀
REPLENISH_COOLDOWN_PREFIX = "replenish:cooldown"  # 冷却期 key 前缀
SCHEDULER_LOCK_TTL = 300  # 分布式锁 TTL（秒），防止死锁
CHECK_INTERVAL = 30  # APScheduler 全局轮询间隔（秒）

INSTANCE_ID = uuid.uuid4().hex[:8]  # 当前实例标识


# =============================================================================
# 调度结果数据结构
# =============================================================================


@dataclass
class ReplenishPlatformResult:
    """单个平台的补号结果."""

    platform_key: str
    dispatched: int  # 本次分发数量
    pool_size_before: int  # 补号前池大小
    pool_size_after: int  # 补号后池大小（估算）
    skipped_reason: str | None = None  # 跳过原因


@dataclass
class ReplenishCheckResult:
    """完整轮询周期的结果."""

    timestamp: str
    platforms_checked: int
    platforms_triggered: int
    total_dispatched: int
    cooldown_skipped: int
    lock_skipped: int
    results: list[ReplenishPlatformResult] = field(default_factory=list)
    duration_ms: int = 0


# =============================================================================
# Redis 分布式锁
# =============================================================================


async def _acquire_lock(redis_client: redis.Redis, platform_key: str) -> bool:
    """尝试获取指定平台的分布式锁.

    Args:
        redis_client: Redis 客户端
        platform_key: 平台标识

    Returns:
        True 获取成功，False 已被其他实例持有
    """
    key = f"{REPLENISH_LOCK_PREFIX}:{platform_key}"
    acquired = await redis_client.set(
        key,
        INSTANCE_ID,
        nx=True,
        ex=SCHEDULER_LOCK_TTL,
    )
    return bool(acquired)


async def _release_lock(redis_client: redis.Redis, platform_key: str) -> None:
    """释放指定平台的分布式锁."""
    key = f"{REPLENISH_LOCK_PREFIX}:{platform_key}"
    await redis_client.delete(key)


# =============================================================================
# 冷却期检查
# =============================================================================


async def _is_in_cooldown(redis_client: redis.Redis, platform_key: str) -> bool:
    """检查平台是否处于冷却期.

    Args:
        redis_client: Redis 客户端
        platform_key: 平台标识

    Returns:
        True 在冷却期内，False 可触发补号
    """
    key = f"{REPLENISH_COOLDOWN_PREFIX}:{platform_key}"
    return bool(await redis_client.exists(key))


async def _set_cooldown(
    redis_client: redis.Redis,
    platform_key: str,
    ttl_seconds: int,
) -> None:
    """设置平台冷却期.

    Args:
        redis_client: Redis 客户端
        platform_key: 平台标识
        ttl_seconds: 冷却期秒数（从 PlatformConfig.pool_interval_seconds 读取）
    """
    key = f"{REPLENISH_COOLDOWN_PREFIX}:{platform_key}"
    await redis_client.setex(key, ttl_seconds, "1")


# =============================================================================
# 平台级补号逻辑
# =============================================================================


async def _check_and_replenish_platform(
    redis_client: redis.Redis,
    platform_id: int,
    db_factory=async_session_maker,
) -> ReplenishPlatformResult | None:
    """检查单个平台并触发补号（如需要）.

    Args:
        redis_client: Redis 客户端
        platform_id: 平台配置 ID
        db_factory: 数据库会话工厂，用于在需要时创建独立会话

    Returns:
        ReplenishPlatformResult 或 None（无需处理）
    """
    async with db_factory() as db:
        platform = await db.get(PlatformConfig, platform_id)
        if platform is None:
            log.warning(f"[PoolReplenishment] Platform id={platform_id} not found")
            return None

        pool_size_service = PoolSizeService(db)

        # ① 检查全局 pool_enabled 标志
        if not platform.pool_enabled:
            return None

        # ② 冷却期检查
        if await _is_in_cooldown(redis_client, platform.platform_key):
            return ReplenishPlatformResult(
                platform_key=platform.platform_key,
                dispatched=0,
                pool_size_before=0,
                pool_size_after=0,
                skipped_reason="in_cooldown",
            )

        # ③ 获取分布式锁（防止多 Master 并发）
        if not await _acquire_lock(redis_client, platform.platform_key):
            return ReplenishPlatformResult(
                platform_key=platform.platform_key,
                dispatched=0,
                pool_size_before=0,
                pool_size_after=0,
                skipped_reason="lock_held",
            )

        try:
            # ④ 查询可用账号数
            pool_size = await pool_size_service.get_available_count(platform.platform_key)

            # ⑤ 池大小充足，无需补号
            if pool_size >= platform.pool_min_size:
                return None

            # ⑥ 计算补号量（受 pool_max_size 上限约束)
            remaining = max(0, platform.pool_max_size - pool_size)
            batch_size = min(platform.pool_batch_size, remaining)

            if batch_size <= 0:
                return ReplenishPlatformResult(
                    platform_key=platform.platform_key,
                    dispatched=0,
                    pool_size_before=pool_size,
                    pool_size_after=pool_size,
                    skipped_reason="max_size_reached",
                )

            # ⑦ 分发补号任务
            dispatched = await _dispatch_replenish_tasks(
                platform=platform,
                batch_size=batch_size,
                db=db,
            )

            # ⑧ 设置冷却期（防止短时间内重复触发）
            await _set_cooldown(
                redis_client,
                platform.platform_key,
                platform.pool_interval_seconds,
            )

            return ReplenishPlatformResult(
                platform_key=platform.platform_key,
                dispatched=dispatched,
                pool_size_before=pool_size,
                pool_size_after=pool_size + dispatched,
            )

        except Exception as e:
            log.exception(f"[PoolReplenishment] Platform {platform.platform_key} error: {e}")
            return ReplenishPlatformResult(
                platform_key=platform.platform_key,
                dispatched=0,
                pool_size_before=0,
                pool_size_after=0,
                skipped_reason=f"error: {e}",
            )
        finally:
            await _release_lock(redis_client, platform.platform_key)


# =============================================================================
# 补号任务分发（从 worker_logic.py 重构提取）
# =============================================================================


async def _dispatch_replenish_tasks(
    platform: PlatformConfig,
    batch_size: int,
    db: AsyncSession,
) -> int:
    """分发补号任务到 Redis 队列.

    从 AVAILABLE 邮箱资产中随机选取 batch_size 个，
    为每个创建 TaskLog（source=auto_replenish）并写入 Redis 队列。

    Args:
        platform: 平台配置
        batch_size: 需要创建的补号任务数
        db: 数据库会话

    Returns:
        int: 实际分发成功的任务数
    """
    from master.core.redis_pool import pool as redis_pool
    from master.models.email_asset import EmailAsset
    from master.models.enums import EmailAssetStatus
    from master.models.task_log import TaskLog

    async with redis_pool.get() as redis_client:
        # 获取平台参数
        mail_sender = getattr(platform, "mail_sender", "") or ""
        mail_keyword = getattr(platform, "mail_keyword", "") or ""
        promo_code = getattr(platform, "promo_code", "") or ""
        upgrade_strategy = getattr(platform, "upgrade_strategy", "NONE") or "NONE"

        # 随机选取未使用的邮箱
        rows = (
            await db.execute(
                select(EmailAsset)
                .where(
                    EmailAsset.status == EmailAssetStatus.AVAILABLE,
                    (EmailAsset.platform_key.is_(None)) | (EmailAsset.platform_key == platform.platform_key),
                )
                .order_by(EmailAsset.assigned_at.asc().nullsfirst())
                .limit(batch_size)
            )
        ).scalars().all()

        if not rows:
            log.warning(
                f"[PoolReplenishment] No available email assets: "
                f"platform={platform.platform_key}"
            )
            return 0

        fernet = settings.encryption.fernet
        dispatched = 0

        for email_asset in rows:
            # 解密邮箱密码
            email_password = email_asset.decrypt_password(fernet)

            # 创建任务记录（显式标记为自动补号）
            task = TaskLog(
                platform_id=platform.id,
                email_asset_id=email_asset.id,
                status="PENDING",
                source="auto_replenish",  # 区分普通注册 vs 补号
            )
            db.add(task)
            await db.flush()
            await db.refresh(task)

            # 标记邮箱已分配
            email_asset.status = EmailAssetStatus.ASSIGNED
            email_asset.assigned_at = datetime.now(UTC)

            # 序列化补号任务写入 Redis 队列
            job_data = {
                "task_id": task.id,
                "task_type": "REGISTER",
                "platform": platform.platform_key,
                "email": email_asset.email,
                "email_password": email_password,
                "email_asset_id": email_asset.id,
                "proxy_url": email_asset.proxy_url or "",
                "master_api_url": f"http://{settings.api_host}:{settings.api_port}",
                "api_key": settings.api_key,
                "replenish": True,
                # 平台配置参数
                "platform_key": platform.platform_key,
                "mail_sender": mail_sender,
                "mail_keyword": mail_keyword,
                "promo_code": promo_code,
                "upgrade_strategy": upgrade_strategy,
            }

            import json

            await redis_client.rpush("master:register_queue", json.dumps(job_data))
            dispatched += 1

        await db.commit()

        # 更新 last_replenishment_at
        await db.execute(
            update(PlatformConfig)
            .where(PlatformConfig.id == platform.id)
            .values(last_replenishment_at=datetime.now(UTC))
        )
        await db.commit()

        log.info(
            f"[PoolReplenishment] Dispatched {dispatched} tasks: "
            f"platform={platform.platform_key}"
        )
        return dispatched


# =============================================================================
# 主入口：轮询调度周期
# =============================================================================


async def run_check() -> ReplenishCheckResult:
    """执行一个完整的账号池补充轮询周期.

    每 30s 由 APScheduler 触发一次。
    遍历所有已启用的平台，检查是否需要补号，需要则分发任务。

    Returns:
        ReplenishCheckResult: 本次轮询的完整结果
    """
    start_time = time.monotonic()
    redis_client = redis.from_url(
        settings.redis.url,
        decode_responses=False,
    )

    try:
        results: list[ReplenishPlatformResult] = []
        cooldown_skipped = 0
        lock_skipped = 0

        async with async_session_maker() as db:
            # 查询所有已启用自动补号的平台，只在当前会话内加载平台 ID 列表
            platform_ids = (
                await db.execute(
                    select(PlatformConfig.id).where(PlatformConfig.pool_enabled == True)  # noqa: E712
                )
            ).scalars().all()

        # 平台级检查与补号在各自独立会话中执行，避免会话越界复用
        for platform_id in platform_ids:
            result = await _check_and_replenish_platform(
                redis_client=redis_client,
                platform_id=platform_id,
            )
            if result:
                results.append(result)
                if result.skipped_reason == "in_cooldown":
                    cooldown_skipped += 1
                elif result.skipped_reason == "lock_held":
                    lock_skipped += 1

        triggered = [r for r in results if r.dispatched > 0]
        elapsed_ms = int((time.monotonic() - start_time) * 1000)
        platforms_checked = len(platform_ids)

        log.info(
            f"[PoolReplenishment] Cycle done: "
            f"checked={platforms_checked} triggered={len(triggered)} "
            f"total_dispatched={sum(r.dispatched for r in triggered)} "
            f"cooldown_skip={cooldown_skipped} lock_skip={lock_skipped} "
            f"duration={elapsed_ms}ms"
        )

        return ReplenishCheckResult(
            timestamp=datetime.now(UTC).isoformat(),
            platforms_checked=platforms_checked,
            platforms_triggered=len(triggered),
            total_dispatched=sum(r.dispatched for r in triggered),
            cooldown_skipped=cooldown_skipped,
            lock_skipped=lock_skipped,
            results=results,
            duration_ms=elapsed_ms,
        )

    except Exception as e:
        log.exception(f"[PoolReplenishment] Cycle failed: {e}")
        return ReplenishCheckResult(
            timestamp=datetime.now(UTC).isoformat(),
            platforms_checked=0,
            platforms_triggered=0,
            total_dispatched=0,
            cooldown_skipped=0,
            lock_skipped=0,
        )

    finally:
        await redis_client.aclose()


# =============================================================================
# APScheduler 调度器（供 lifespan 统一注册）
# =============================================================================

_scheduler = None


def start_scheduler() -> None:
    """启动后台调度器（每 30s 轮询所有平台）.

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
            "[PoolReplenishmentScheduler] APScheduler 未安装，跳过定时任务注册。"
            "请使用 `pip install apscheduler` 启用自动补号。"
        )
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        run_check,
        IntervalTrigger(seconds=CHECK_INTERVAL),
        id="pool_replenishment",
        name="账号池自动补充",
        replace_existing=True,
        misfire_grace_time=60,
    )
    _scheduler.start()
    log.info("[PoolReplenishmentScheduler] 后台调度器已启动（每 30s 轮询）")


def stop_scheduler() -> None:
    """停止后台调度器。"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("[PoolReplenishmentScheduler] 后台调度器已停止")
