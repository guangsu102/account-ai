"""Cursor account selection strategy — scoring, affinity, and selection logic.

Extracts from CursorPoolManager:
- _score_account, _is_exhausted, _is_usable
- _get_affinity_binding, _fetch_candidate_pools
- select_account, bind_user
- AccountLock, acquire_account_lock, ScoredAccount
"""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, AsyncIterator

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import retry, wait_exponential, stop_after_attempt

from master.core.logging import log
from master.models.account import Account
from master.models.cursor_account_pool import CursorAccountPool
from master.models.cursor_user_binding import CursorUserBinding
from master.models.enums import AccountStatus

if TYPE_CHECKING:
    from sqlalchemy.orm import selectinload


# =============================================================================
# Constants
# =============================================================================

ACCOUNT_LOCK_TTL_SECONDS = 30


# =============================================================================
# Scored result
# =============================================================================


@dataclass
class ScoredAccount:
    """评分选号结果。"""

    pool: CursorAccountPool
    score: float
    is_affinity_match: bool


# =============================================================================
# Redis distributed lock
# =============================================================================


class AccountLock:
    """Redis 分布式账号锁。

    确保同一账号同一时间只处理一个请求，支持自动续期和超时释放。
    """

    __slots__ = ("_redis", "_key", "_token", "_ttl")

    def __init__(self, redis_client: redis.Redis, account_id: int, ttl: int = ACCOUNT_LOCK_TTL_SECONDS) -> None:
        self._redis = redis_client
        self._key = f"cursor:lock:{account_id}"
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
        """释放锁（仅释放自己持有的锁）。"""
        lua = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("del", KEYS[1])
        else
            return 0
        end
        """
        await self._redis.eval(lua, 1, self._key, self._token)

    async def extend(self, extra_seconds: int = 30) -> bool:
        """延长锁的 TTL（自动续期）。"""
        lua = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("expire", KEYS[1], ARGV[2])
        else
            return 0
        end
        """
        result = await self._redis.eval(
            lua, 1, self._key, self._token, self._ttl + extra_seconds
        )
        return bool(result)

    @property
    def key(self) -> str:
        return self._key


@asynccontextmanager
async def acquire_account_lock(
    redis_client: redis.Redis,
    account_id: int,
    timeout: float = 5.0,
) -> AsyncIterator[AccountLock]:
    """获取账号锁的上下文管理器。

    Args:
        redis_client: Redis 客户端
        account_id: 账号 ID
        timeout: 获取锁的最大等待时间（秒）

    Yields:
        AccountLock 实例

    Raises:
        TimeoutError: 无法在指定时间内获取锁
    """
    lock = AccountLock(redis_client, account_id)
    start = time.monotonic()
    while True:
        if await lock.acquire():
            try:
                yield lock
                return
            finally:
                await lock.release()
        elapsed = time.monotonic() - start
        if elapsed >= timeout:
            raise TimeoutError(f"无法获取账号锁 {lock.key}，等待超时")
        await asyncio.sleep(0.1)


# =============================================================================
# NoAvailableAccountError
# =============================================================================


class NoAvailableAccountError(Exception):
    """无可用账号时抛出。"""

    def __init__(self, reason: str = "无可用账号") -> None:
        super().__init__(reason)
        self.reason = reason


# =============================================================================
# Strategy helpers
# =============================================================================


def score_account(pool: CursorAccountPool, is_affinity: bool) -> float:
    """计算账号评分。

    评分公式：
    score = (is_affinity_match) * 1000                         # 亲和性命中优先
          + (credit_remaining / effective_limit) * 0.45       # 剩余额度比例
          + (trial_days_left / 14) * 0.25                     # 剩余试用天数
          + (health_score / 100) * 0.15                       # 健康分
          - (consecutive_failures * 8)                         # 失败惩罚

    Args:
        pool: 账号池记录
        is_affinity: 是否命中会话亲和性

    Returns:
        评分（越高越优先）
    """
    affinity_bonus = 1000.0 if is_affinity else 0.0

    effective_limit = pool.effective_limit()
    credit_ratio = pool.credit_remaining / effective_limit if effective_limit > 0 else 0.0
    credit_score = min(max(credit_ratio, 0.0), 1.0) * 0.45

    trial_days = pool.trial_days_left()
    trial_score = min(max(trial_days / 14, 0.0), 1.0) * 0.25

    health_score = pool.health_score / 100.0 * 0.15

    failure_penalty = pool.consecutive_failures * 8.0

    return affinity_bonus + credit_score + trial_score + health_score - failure_penalty


def is_exhausted(pool: CursorAccountPool) -> bool:
    """判断账号是否耗尽（需剔除）。"""
    if pool.credit_remaining <= 0:
        spent = pool.credit_total_spent
        effective_limit = pool.effective_limit()
        if spent > effective_limit:
            return True
    if pool.account and pool.account.trial_end_date:
        if pool.account.trial_end_date < datetime.now(UTC):
            return True
    if pool.consecutive_failures >= 5:
        return True
    return False


def is_usable(pool: CursorAccountPool) -> bool:
    """判断账号是否可用（健康且未耗尽）。"""
    if pool.health_score <= 0:
        return False
    if pool.consecutive_failures >= 5:
        return False
    if pool.is_rate_limited():
        return False
    if is_exhausted(pool):
        return False
    return True


# =============================================================================
# Selection methods
# =============================================================================


async def get_affinity_binding(
    session: AsyncSession,
    user_id: str,
) -> CursorUserBinding | None:
    """查询用户的亲和性绑定（附加 account_pool 预加载）。"""
    result = await session.execute(
        select(CursorUserBinding)
        .options(selectinload(CursorUserBinding.account_pool))
        .where(CursorUserBinding.user_id == user_id)
    )
    return result.scalar_one_or_none()


@retry(wait=wait_exponential(min=1, max=10), stop=stop_after_attempt(3))
async def fetch_candidate_pools(
    session: AsyncSession,
    platform_id: int,
) -> list[CursorAccountPool]:
    """从数据库批量加载候选账号（带关联 account 预加载）。"""
    now = datetime.now(UTC)
    result = await session.execute(
        select(CursorAccountPool)
        .join(Account)
        .options(selectinload(CursorAccountPool.account))
        .where(
            Account.platform_id == platform_id,
            Account.status == AccountStatus.AVAILABLE,
            (CursorAccountPool.rate_limit_until.is_(None))  # type: ignore[arg-type, unused-expression]
            | (CursorAccountPool.rate_limit_until < now),  # type: ignore[arg-type]
        )
        .order_by(CursorAccountPool.health_score.desc())
        .limit(50),
    )
    return list(result.scalars().all())


async def get_platform_id(session: AsyncSession) -> int:
    """获取 Cursor 平台的 ID（懒加载缓存）。"""
    from master.models.platform_config import PlatformConfig

    result = await session.execute(
        select(PlatformConfig.id).where(PlatformConfig.platform_key == "cursor")
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise RuntimeError("Platform 'cursor' 未在 platform_configs 表中配置")
    return row


async def select_account(
    session: AsyncSession,
    redis_client: redis.Redis,
    user_id: str | None = None,
) -> tuple[CursorAccountPool, AccountLock]:
    """选择最优账号。

    策略：亲和性命中优先，否则按评分公式选最高分账号。

    Args:
        session: 异步数据库会话
        redis_client: 异步 Redis 客户端
        user_id: 调用方用户标识（用于会话亲和性）

    Returns:
        (选中的账号池记录, 账号分布式锁) 元组

    Raises:
        NoAvailableAccountError: 账号池为空或无可用账号
    """
    platform_id = await get_platform_id(session)

    affinity_binding: CursorUserBinding | None = None
    if user_id:
        affinity_binding = await get_affinity_binding(session, user_id)
        if affinity_binding and not affinity_binding.is_active():
            unbind_reason = "绑定账号已不可用（禁用/过期/耗尽），自动解绑"
            affinity_binding.unbind(unbind_reason)
            log.warning(
                f"用户 {user_id} 亲和性绑定解绑: {unbind_reason} "
                f"(pool_id={affinity_binding.account_pool_id})"
            )
            affinity_binding = None

    candidate_pools = await fetch_candidate_pools(session, platform_id)
    if not candidate_pools:
        raise NoAvailableAccountError("账号池为空，所有账号均不可用")

    scored: list[ScoredAccount] = []
    for pool in candidate_pools:
        is_affinity = (
            affinity_binding is not None
            and pool.id == affinity_binding.account_pool_id
        )
        if is_usable(pool):
            sc = score_account(pool, is_affinity)
            scored.append(ScoredAccount(pool=pool, score=sc, is_affinity_match=is_affinity))

    if not scored:
        raise NoAvailableAccountError("无可用账号（全部不健康或已耗尽）")

    scored.sort(key=lambda x: x.score, reverse=True)
    best = scored[0]

    try:
        lock = await acquire_account_lock(redis_client, best.pool.id)
        log.debug(
            f"选号: pool_id={best.pool.id}, score={best.score:.3f}, "
            f"affinity={best.is_affinity_match}"
        )
        return best.pool, lock
    except TimeoutError as e:
        log.warning(f"账号 {best.pool.id} 锁获取超时，尝试下一个: {e}")
        for s in scored[1:]:
            try:
                lock = await acquire_account_lock(redis_client, s.pool.id)
                log.debug(f"选号(fallback): pool_id={s.pool.id}, score={s.score:.3f}")
                return s.pool, lock
            except TimeoutError:
                continue
        raise NoAvailableAccountError("所有候选账号锁获取超时") from e


async def bind_user(session: AsyncSession, user_id: str, pool_id: int) -> None:
    """将用户绑定到指定账号。

    Args:
        session: 数据库会话
        user_id: 用户标识
        pool_id: 账号池 ID
    """
    binding = CursorUserBinding(user_id=user_id, account_pool_id=pool_id)
    session.add(binding)
    await session.flush()
    log.info(f"用户 {user_id} 绑定到账号池 {pool_id}")
