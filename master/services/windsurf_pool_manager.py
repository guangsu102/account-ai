"""Windsurf 账号池调度器.

实现基于每日/每周 Quota 的账号池调度核心逻辑：
- 账号选择（配额感知：优先选有每日剩余配额的账号，fallback 到每周剩余配额）
- 健康分管理（成功递增 + 失败递减，与配额状态独立）
- 失败计数与封禁检测（仅针对 API 错误，不针对配额耗尽）
- Redis 分布式账号锁
- Quota 消费追踪与周期重置
- 池统计查询

与 CursorPoolManager 的差异：
  - 无 Token 刷新（无 24h 过期机制）
  - 有每日/每周 Quota 感知调度
  - 配额耗尽不扣健康分（只标记为暂时不可用）
  - 429 响应需要区分：配额耗尽（等重置）vs 频率限流（短暂冷却）
"""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, AsyncIterator

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.core.logging import log
from master.models.account import Account
from master.models.enums import AccountStatus
from master.models.windsurf_account_pool import (
    WindsurfAccountPool,
    WindsurfTier,
    TIER_QUOTA_LIMITS,
)

if TYPE_CHECKING:
    pass


# =============================================================================
# 常量与配置
# =============================================================================

ACCOUNT_LOCK_TTL_SECONDS = 30  # 账号分布式锁 TTL（秒）
FAIL_THRESHOLD = 5  # 连续失败次数阈值，达到后账号被封禁
HEALTH_SCORE_INCREMENT = 5  # 成功调用后健康分增量
HEALTH_SCORE_DECREMENT = 15  # 失败调用后健康分减量

# Rate Limit 冷却时间（秒）：频率限流 vs 配额耗尽的区分
RATE_LIMIT_COOLDOWN_SECONDS = 30  # 频率限流：短暂冷却后重试
QUOTA_EXHAUSTED_COOLDOWN_SECONDS = 300  # 配额耗尽：5分钟后再次尝试（给重置检查留机会）


# =============================================================================
# Redis 分布式锁
# =============================================================================


class WindsurfAccountLock:
    """Redis 分布式账号锁（针对 Windsurf 账号池）。

    确保同一账号同一时间只处理一个请求。
    """

    __slots__ = ("_redis", "_key", "_token", "_ttl")

    def __init__(self, redis_client: redis.Redis, account_id: int, ttl: int = ACCOUNT_LOCK_TTL_SECONDS) -> None:
        self._redis = redis_client
        self._key = f"windsurf:lock:{account_id}"
        self._token = f"{time.time_ns()}"
        self._ttl = ttl

    async def acquire(self) -> bool:
        """尝试获取锁。

        Returns:
            True if lock acquired, False if already held by another process.
        """
        acquired = await self._redis.set(
            self._key,
            self._token,
            nx=True,
            ex=self._ttl,
        )
        return bool(acquired)

    async def release(self) -> None:
        """释放锁（仅释放自己持有的锁，防止误删他人锁）。"""
        lua = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("del", KEYS[1])
        else
            return 0
        end
        """
        await self._redis.eval(lua, 1, self._key, self._token)

    @property
    def key(self) -> str:
        return self._key


@asynccontextmanager
async def acquire_windsurf_account_lock(
    redis_client: redis.Redis,
    account_id: int,
    timeout: float = 5.0,
) -> AsyncIterator[WindsurfAccountLock]:
    """获取 Windsurf 账号锁的上下文管理器。

    Args:
        redis_client: Redis 客户端
        account_id: 账号 ID
        timeout: 获取锁的最大等待时间（秒）

    Yields:
        WindsurfAccountLock 实例
    """
    lock = WindsurfAccountLock(redis_client, account_id)
    elapsed = 0.0
    interval = 0.05

    while elapsed < timeout:
        if await lock.acquire():
            try:
                yield lock
                return
            finally:
                await lock.release()

        await asyncio.sleep(interval)
        elapsed += interval
        interval = min(interval * 1.5, 0.5)

    raise WindsurfAccountLockError(
        f"Cannot acquire lock for account {account_id} after {timeout}s timeout"
    )


class WindsurfAccountLockError(Exception):
    """无法获取账号锁异常。"""
    pass


# =============================================================================
# 无可用账号异常
# =============================================================================


class NoWindsurfAccountError(Exception):
    """无可用 Windsurf 账号时抛出。

    Attributes:
        reason: 详细原因描述
        quota_exhausted: 是否因配额耗尽无可用账号
        pool_stats: 池统计信息（可选）
    """

    def __init__(
        self,
        reason: str,
        quota_exhausted: bool = False,
        pool_stats: dict | None = None,
    ) -> None:
        self.reason = reason
        self.quota_exhausted = quota_exhausted
        self.pool_stats = pool_stats
        super().__init__(reason)


# =============================================================================
# 账号选择结果
# =============================================================================


@dataclass
class WindsurfSelectedAccount:
    """选中的 Windsurf 账号。"""

    pool: WindsurfAccountPool
    lock: WindsurfAccountLock
    quota_tier: str  # "daily" | "weekly" — 配额消耗来源


# =============================================================================
# 配额重置调度器（供外部调用）
# =============================================================================


async def reset_quota_if_needed(
    session: AsyncSession,
    account_id: int,
) -> tuple[bool, bool]:
    """检查并重置过期的配额。

    Args:
        session: 数据库会话
        account_id: 账号 ID

    Returns:
        (daily_reset, weekly_reset): 是否重置了每日/每周配额
    """
    from master.models.windsurf_account_pool import WindsurfAccountPool

    result = await session.execute(
        select(WindsurfAccountPool).where(WindsurfAccountPool.account_id == account_id)
    )
    pool = result.scalar_one_or_none()
    if pool is None:
        return False, False

    now_utc = datetime.now(UTC)
    daily_reset = False
    weekly_reset = False

    # 检查每日重置：UTC 00:00
    if now_utc.hour == 0 and now_utc.minute < 5:
        pool.reset_daily_quota()
        daily_reset = True

    # 检查每周重置：UTC 00:00 Monday
    if now_utc.weekday() == 0 and now_utc.hour == 0 and now_utc.minute < 5:
        pool.reset_weekly_quota()
        weekly_reset = True

    return daily_reset, weekly_reset


# =============================================================================
# 调度器主类
# =============================================================================


class WindsurfPoolManager:
    """Windsurf 账号池调度器（Quota 感知版）。

    负责账号选择（配额感知）、健康管理、失败上报、配额追踪和账号池统计。

    选号策略（Quota 感知 + 健康分优先）：
      1. 按 daily_quota_remaining 降序（优先选还有每日配额的账号）
      2. 同分时按 weekly_quota_remaining 降序（其次选还有每周配额的账号）
      3. 同分时按 health_score 降序（健康账号优先）
      4. 末分时按 last_used_at 升序（LRU 轮询）
      5. 过滤掉已封禁账号（health_score == 0 或 consecutive_failures >= FAIL_THRESHOLD）
      6. 过滤掉配额已耗尽的账号（daily + weekly 都用光）
    """

    def __init__(self, session: AsyncSession, redis_client: redis.Redis) -> None:
        self._session = session
        self._redis = redis_client
        self._platform_id: int | None = None

    # -------------------------------------------------------------------------
    # 内部辅助
    # -------------------------------------------------------------------------

    async def _get_platform_id(self) -> int:
        """获取 Windsurf 平台 ID（缓存）。"""
        if self._platform_id is not None:
            return self._platform_id

        from master.models.platform_config import PlatformConfig
        from master.models.enums import PlatformStatus

        result = await self._session.execute(
            select(PlatformConfig.id).where(
                PlatformConfig.platform_key == "windsurf",
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
        pid = result.scalar_one_or_none()
        if pid is None:
            raise RuntimeError("Platform 'windsurf' not found or disabled in platform_configs table")

        self._platform_id = pid
        return pid

    # -------------------------------------------------------------------------
    # 账号选择（Quota 感知）
    # -------------------------------------------------------------------------

    async def select_account(
        self,
    ) -> tuple[WindsurfAccountPool, WindsurfAccountLock, str]:
        """选择最合适的健康账号并加锁（Quota 感知版）。

        配额优先级：daily_remaining > weekly_remaining > health_score > LRU

        Returns:
            (pool, lock, quota_tier) 元组
              - pool: 选中的账号池记录
              - lock: 分布式锁（调用方使用完毕后必须释放）
              - quota_tier: 配额消耗来源（"daily" | "weekly" | "unlimited"）
              - free 账号无 premium 配额，返回 "unlimited"

        Raises:
            NoWindsurfAccountError: 无可用账号时抛出（quota_exhausted=True 表示配额耗尽）
        """
        platform_id = await self._get_platform_id()

        result = await self._session.execute(
            select(WindsurfAccountPool)
            .join(Account)
            .where(
                Account.platform_id == platform_id,
                Account.status == AccountStatus.AVAILABLE,
                WindsurfAccountPool.health_score > 0,
                WindsurfAccountPool.consecutive_failures < FAIL_THRESHOLD,
            )
            .order_by(
                # 每日剩余配额降序
                WindsurfAccountPool.daily_tokens_used.asc(),
                # 每周剩余配额降序（= weekly_tokens_used 升序）
                WindsurfAccountPool.weekly_tokens_used.asc(),
                # 健康分降序
                WindsurfAccountPool.health_score.desc(),
                # LRU
                WindsurfAccountPool.last_used_at.asc().nullsfirst(),
            )
            .limit(20),
        )
        candidates = list(result.scalars().all())

        if not candidates:
            stats = await self.get_pool_stats()
            raise NoWindsurfAccountError(
                f"No healthy Windsurf accounts available. Pool stats: {stats}",
                quota_exhausted=False,
                pool_stats=stats,
            )

        # 尝试获取候选账号的锁，并检查配额
        quota_exhausted_pools: list[WindsurfAccountPool] = []
        for pool in candidates:
            # 配额耗尽的账号跳过（free 账号除外）
            if pool.tier != WindsurfTier.FREE and pool.is_quota_exhausted():
                quota_exhausted_pools.append(pool)
                continue

            lock = WindsurfAccountLock(self._redis, pool.account_id)
            if await lock.acquire():
                # 确定配额消耗层级
                if pool.tier == WindsurfTier.FREE:
                    quota_tier = "unlimited"
                elif pool.daily_quota_remaining() > 0:
                    quota_tier = "daily"
                else:
                    quota_tier = "weekly"

                log.info(
                    f"[WindsurfPool] Selected account_id={pool.account_id} "
                    f"(tier={pool.tier}, health={pool.health_score}, "
                    f"quota_tier={quota_tier}, "
                    f"daily_remaining={pool.daily_quota_remaining()}, "
                    f"weekly_remaining={pool.weekly_quota_remaining()})"
                )
                return pool, lock, quota_tier

        # 所有候选都无配额，抛出配额耗尽异常
        stats = await self.get_pool_stats()
        if quota_exhausted_pools:
            pool_ids = [p.account_id for p in quota_exhausted_pools]
            reason = (
                f"All Windsurf accounts quota exhausted. "
                f"Quota-exhausted account_ids: {pool_ids}. "
                f"Pool stats: {stats}"
            )
        else:
            reason = f"All candidate accounts are currently locked. Pool stats: {stats}"

        raise NoWindsurfAccountError(
            reason,
            quota_exhausted=bool(quota_exhausted_pools),
            pool_stats=stats,
        )

    # -------------------------------------------------------------------------
    # 状态上报
    # -------------------------------------------------------------------------

    async def report_success(
        self,
        pool_id: int,
        tokens_used: int = 0,
    ) -> None:
        """上报一次成功的 API 调用。

        更新健康分、重置失败计数、更新最近使用时间、记录配额消耗。

        Args:
            pool_id: WindsurfAccountPool 的 ID
            tokens_used: 本次请求消耗的 token 数（用于配额追踪）
        """
        result = await self._session.execute(
            select(WindsurfAccountPool).where(WindsurfAccountPool.id == pool_id)
        )
        pool = result.scalar_one_or_none()
        if pool is None:
            log.warning(f"[WindsurfPool] report_success: pool_id={pool_id} not found")
            return

        pool.mark_success()
        if tokens_used > 0:
            pool.consume_quota(tokens_used)
        await self._session.flush()
        log.debug(
            f"[WindsurfPool] Success pool_id={pool_id}, "
            f"tokens_used={tokens_used}, "
            f"health={pool.health_score}, "
            f"daily_remaining={pool.daily_quota_remaining()}, "
            f"weekly_remaining={pool.weekly_quota_remaining()}"
        )

    async def report_failure(
        self,
        pool_id: int,
        reason: str | None = None,
        tokens_used: int = 0,
    ) -> None:
        """上报一次失败的 API 调用（非配额原因）。

        累加失败计数，健康分衰减。超过阈值后账号被封禁。

        Args:
            pool_id: WindsurfAccountPool 的 ID
            reason: 失败原因（用于日志记录）
            tokens_used: 失败请求已消耗的 token 数（记录配额消耗）
        """
        result = await self._session.execute(
            select(WindsurfAccountPool).where(WindsurfAccountPool.id == pool_id)
        )
        pool = result.scalar_one_or_none()
        if pool is None:
            log.warning(f"[WindsurfPool] report_failure: pool_id={pool_id} not found")
            return

        # 记录本次请求的配额消耗（即使失败也要计费）
        if tokens_used > 0:
            pool.consume_quota(tokens_used)

        pool.mark_failure(fail_threshold=FAIL_THRESHOLD)
        await self._session.flush()

        if not pool.is_healthy(fail_threshold=FAIL_THRESHOLD):
            log.warning(
                f"[WindsurfPool] Account pool_id={pool_id} banned "
                f"(health={pool.health_score}, failures={pool.consecutive_failures})"
            )
        else:
            log.info(
                f"[WindsurfPool] Failure pool_id={pool_id}: {reason or 'unknown'}, "
                f"health={pool.health_score}, failures={pool.consecutive_failures}"
            )

    async def report_rate_limit(
        self,
        pool_id: int,
        is_quota_exhausted: bool = False,
        tokens_used: int = 0,
    ) -> None:
        """上报一次限流错误。

        区分两种限流：
          - 配额耗尽（Quota Exhausted）：等每日/每周重置，不扣健康分
          - 频率限流（Rate Limit）：短暂冷却后重试，扣健康分

        Args:
            pool_id: WindsurfAccountPool 的 ID
            is_quota_exhausted: 是否为配额耗尽导致的 429
            tokens_used: 本次请求已消耗的 token 数
        """
        result = await self._session.execute(
            select(WindsurfAccountPool).where(WindsurfAccountPool.id == pool_id)
        )
        pool = result.scalar_one_or_none()
        if pool is None:
            log.warning(f"[WindsurfPool] report_rate_limit: pool_id={pool_id} not found")
            return

        if is_quota_exhausted:
            # 配额耗尽：记录配额消耗，但不扣健康分，不增加失败计数
            if tokens_used > 0:
                pool.consume_quota(tokens_used)
            await self._session.flush()
            log.info(
                f"[WindsurfPool] Quota exhausted pool_id={pool_id} "
                f"(tier={pool.tier}, daily={pool.daily_quota_remaining()}, "
                f"weekly={pool.weekly_quota_remaining()}). Waiting for reset."
            )
        else:
            # 频率限流：按普通失败处理
            await self.report_failure(pool_id, reason="rate_limit", tokens_used=tokens_used)

    # -------------------------------------------------------------------------
    # 池统计
    # -------------------------------------------------------------------------

    async def get_pool_stats(self) -> dict:
        """返回 Windsurf 账号池统计信息（包含 Quota 状态）。

        Returns:
            包含各状态账号数量和配额汇总的字典
        """
        platform_id = await self._get_platform_id()

        result = await self._session.execute(
            select(WindsurfAccountPool)
            .join(Account)
            .where(Account.platform_id == platform_id)
        )
        all_pools = list(result.scalars().all())

        total = len(all_pools)
        healthy = sum(
            1 for p in all_pools
            if p.health_score > 0 and p.consecutive_failures < FAIL_THRESHOLD
        )
        banned = sum(
            1 for p in all_pools
            if p.health_score == 0 or p.consecutive_failures >= FAIL_THRESHOLD
        )
        quota_exhausted = sum(
            1 for p in all_pools
            if p.tier != WindsurfTier.FREE and p.is_quota_exhausted()
        )
        avg_health = sum(p.health_score for p in all_pools) / total if total > 0 else 0.0
        total_daily_used = sum(p.daily_tokens_used for p in all_pools)
        total_weekly_used = sum(p.weekly_tokens_used for p in all_pools)
        total_daily_limit = sum(p.daily_quota_limit() for p in all_pools)
        total_weekly_limit = sum(p.weekly_quota_limit() for p in all_pools)

        return {
            "total": total,
            "healthy": healthy,
            "banned": banned,
            "quota_exhausted": quota_exhausted,
            "avg_health_score": round(avg_health, 2),
            "total_daily_used": total_daily_used,
            "total_daily_limit": total_daily_limit,
            "total_weekly_used": total_weekly_used,
            "total_weekly_limit": total_weekly_limit,
        }
