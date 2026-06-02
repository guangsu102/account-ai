"""Cursor account pool manager.

Implements Phase 2.75 core scheduling logic:
- Credit system (credit_base / credit_remaining / credit_overage_pct)
- Dynamic overage tolerance adjustment
- Session affinity (delegated to cursor_select_strategy)
- Account reporting: success / failure / rate_limit
- Account expiration check
- Token expiry detection
- Stats and monitoring
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.logging import log
from master.models.account import Account
from master.models.cursor_account_pool import CursorAccountPool
from master.models.enums import AccountStatus

from master.services.cursor_select_strategy import (
    ACCOUNT_LOCK_TTL_SECONDS,
    AccountLock,
    NoAvailableAccountError,
    ScoredAccount,
    acquire_account_lock,
    bind_user as strategy_bind_user,
    fetch_candidate_pools,
    get_affinity_binding,
    get_platform_id,
    is_exhausted as check_exhausted,
    is_usable as check_usable,
    score_account,
    select_account as strategy_select_account,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import selectinload


# =============================================================================
# Constants
# =============================================================================

CYCLE_SIZE = 10  # 每个调整周期的请求数
HIGH_BURN_THRESHOLD = 0.90  # 高消耗阈值（有效上限的 90%）
LOW_BURN_THRESHOLD = 0.50  # 低消耗阈值（有效上限的 50%）
MAX_OVERAGE_PCT = 1.0  # 超额容忍上限
MIN_OVERAGE_PCT = 0.5  # 超额容忍下限
TOKEN_EXPIRY_BUFFER_HOURS = 4  # Token 过期提前 4 小时刷新


# =============================================================================
# CursorPoolManager
# =============================================================================


class CursorPoolManager:
    """Cursor 账号池调度器。

    负责：
    - 选号（亲和性优先 + 评分公式）→ cursor_select_strategy
    - 成功/失败调用上报
    - 动态超额容忍调整
    - 账号剔除检测
    - Token 刷新触发
    """

    def __init__(self, session: AsyncSession, redis_client: redis.Redis) -> None:
        """初始化调度器。

        Args:
            session: 异步数据库会话
            redis_client: 异步 Redis 客户端
        """
        self._session = session
        self._redis = redis_client

    # -------------------------------------------------------------------------
    # Account selection (delegated)
    # -------------------------------------------------------------------------

    async def select_account(
        self,
        user_id: str | None = None,
    ) -> tuple[CursorAccountPool, AccountLock]:
        """选择最优账号。

        策略：亲和性命中优先，否则按评分公式选最高分账号。

        Args:
            user_id: 调用方用户标识（用于会话亲和性）

        Returns:
            (选中的账号池记录, 账号分布式锁) 元组

        Raises:
            NoAvailableAccountError: 账号池为空或无可用账号
        """
        return await strategy_select_account(self._session, self._redis, user_id)

    async def bind_user(self, user_id: str, pool_id: int) -> None:
        """将用户绑定到指定账号。

        Args:
            user_id: 用户标识
            pool_id: 账号池 ID
        """
        await strategy_bind_user(self._session, user_id, pool_id)

    # -------------------------------------------------------------------------
    # Success / Failure reporting
    # -------------------------------------------------------------------------

    async def report_success(
        self,
        pool_id: int,
        spent_cents: int = 0,
    ) -> None:
        """上报成功调用。

        - 更新健康分（+5，上限 100）
        - 重置连续失败计数
        - 更新余额（如有消耗）
        - 重置周期计数

        Args:
            pool_id: 账号池 ID
            spent_cents: 本次消耗的美分数（可选）
        """
        pool = await self._session.get(CursorAccountPool, pool_id)
        if not pool:
            log.warning(f"report_success: pool_id={pool_id} 不存在")
            return

        pool.mark_success()

        if spent_cents > 0:
            pool.credit_remaining -= spent_cents
            pool.credit_total_spent += spent_cents

        pool.cycle_request_count += 1

        await self._session.flush()
        log.debug(
            f"report_success: pool_id={pool_id}, spent={spent_cents}, "
            f"credit_remaining={pool.credit_remaining}, failures={pool.consecutive_failures}"
        )

        if pool.cycle_request_count >= CYCLE_SIZE:
            await self._adjust_overage(pool)

    async def report_failure(
        self,
        pool_id: int,
        error: str | None = None,
        is_rate_limit: bool = False,
    ) -> None:
        """上报失败调用。

        - 健康分衰减（-15）
        - 连续失败计数 +1
        - 连续失败 >= 5 → 账号熔断（health=0）

        Args:
            pool_id: 账号池 ID
            error: 错误信息（用于日志）
            is_rate_limit: 是否为 Rate Limit 错误（触发冷却）
        """
        pool = await self._session.get(CursorAccountPool, pool_id)
        if not pool:
            log.warning(f"report_failure: pool_id={pool_id} 不存在")
            return

        pool.mark_failure()

        if is_rate_limit:
            pool.rate_limit_until = datetime.now(UTC) + timedelta(minutes=5)

        await self._session.flush()
        log.warning(
            f"report_failure: pool_id={pool_id}, error={error}, "
            f"health={pool.health_score}, failures={pool.consecutive_failures}"
        )

        if pool.consecutive_failures >= 5:
            log.error(f"账号池 {pool_id} 触发熔断（连续失败 >= 5）")

    async def report_rate_limit(self, pool_id: int, retry_after_seconds: int = 300) -> None:
        """上报 Rate Limit，设置冷却期。

        Args:
            pool_id: 账号池 ID
            retry_after_seconds: 冷却时长（秒），默认 5 分钟
        """
        pool = await self._session.get(CursorAccountPool, pool_id)
        if not pool:
            return

        pool.rate_limit_until = datetime.now(UTC) + timedelta(seconds=retry_after_seconds)
        await self._session.flush()
        log.warning(f"账号池 {pool_id} 进入 Rate Limit 冷却期 {retry_after_seconds}s")

    # -------------------------------------------------------------------------
    # Dynamic overage adjustment
    # -------------------------------------------------------------------------

    async def _adjust_overage(self, pool: CursorAccountPool) -> None:
        """动态调整超额容忍参数。

        算法：
        - 高消耗（> 90% 有效上限持续 2 周期）→ overage_pct += 0.1（最多到 1.0）
        - 低消耗（< 50% 有效上限持续 3 周期）→ overage_pct -= 0.1（最少到 0.5）

        Args:
            pool: 账号池记录（已刷新到最新）
        """
        effective_limit = pool.effective_limit()
        consumed = effective_limit - pool.credit_remaining
        burn_ratio = consumed / effective_limit if effective_limit > 0 else 0.0

        if burn_ratio > HIGH_BURN_THRESHOLD:
            pool.cycle_high_burn_count += 1
            pool.cycle_low_burn_count = 0
            if pool.cycle_high_burn_count >= 2:
                old_pct = float(pool.credit_overage_pct)
                new_pct = min(old_pct + 0.1, MAX_OVERAGE_PCT)
                pool.credit_overage_pct = new_pct
                log.info(
                    f"账号池 {pool.id} 高消耗触发超额容忍上调: "
                    f"{old_pct:.2f} → {new_pct:.2f} (有效上限 ${new_pct * 20:.2f})"
                )
                pool.cycle_high_burn_count = 0
        elif burn_ratio < LOW_BURN_THRESHOLD:
            pool.cycle_low_burn_count += 1
            pool.cycle_high_burn_count = 0
            if pool.cycle_low_burn_count >= 3:
                old_pct = float(pool.credit_overage_pct)
                new_pct = max(old_pct - 0.1, MIN_OVERAGE_PCT)
                pool.credit_overage_pct = new_pct
                log.info(
                    f"账号池 {pool.id} 低消耗触发超额容忍下调: "
                    f"{old_pct:.2f} → {new_pct:.2f} (有效上限 ${new_pct * 20:.2f})"
                )
                pool.cycle_low_burn_count = 0
        else:
            pool.cycle_high_burn_count = 0
            pool.cycle_low_burn_count = 0

        pool.cycle_request_count = 0
        await self._session.flush()

    # -------------------------------------------------------------------------
    # Account expiration check
    # -------------------------------------------------------------------------

    async def check_expiration(self) -> list[int]:
        """检查并剔除过期/耗尽账号。

        Returns:
            被剔除的账号池 ID 列表
        """
        now = datetime.now(UTC)
        ejected: list[int] = []

        result = await self._session.execute(
            select(CursorAccountPool)
            .options(selectinload(CursorAccountPool.account))
            .where(CursorAccountPool.health_score > 0)
        )
        all_pools = list(result.scalars().all())

        for pool in all_pools:
            reason: str | None = None
            if pool.credit_remaining <= 0:
                if pool.credit_total_spent > pool.effective_limit():
                    reason = "EXHAUSTED"
            if pool.account and pool.account.trial_end_date:
                if pool.account.trial_end_date < now:
                    reason = "EXPIRED"
            if pool.consecutive_failures >= 5:
                reason = "BANNED"

            if reason:
                pool.health_score = 0
                await self._session.flush()
                log.warning(f"账号池 {pool.id} 触发剔除: {reason}")
                ejected.append(pool.id)

        return ejected

    # -------------------------------------------------------------------------
    # Token expiry detection
    # -------------------------------------------------------------------------

    async def get_tokens_near_expiry(
        self,
        buffer_hours: int = TOKEN_EXPIRY_BUFFER_HOURS,
    ) -> list[CursorAccountPool]:
        """获取即将过期的 Token（供定时任务触发刷新）。

        Args:
            buffer_hours: 提前多少小时视为即将过期

        Returns:
            即将过期或已过期的账号池列表
        """
        threshold = datetime.now(UTC) + timedelta(hours=buffer_hours)
        result = await self._session.execute(
            select(CursorAccountPool)
            .join(Account)
            .options(selectinload(CursorAccountPool.account))
            .where(
                Account.status == AccountStatus.AVAILABLE,
                CursorAccountPool.health_score > 0,
                CursorAccountPool.token_expires_at < threshold,
            )
        )
        return list(result.scalars().all())

    # -------------------------------------------------------------------------
    # Stats & monitoring
    # -------------------------------------------------------------------------

    async def get_pool_stats(self) -> dict:
        """返回账号池统计信息。

        Returns:
            包含各状态账号数量的字典
        """
        platform_id = await get_platform_id(self._session)

        result = await self._session.execute(
            select(CursorAccountPool)
            .join(Account)
            .where(Account.platform_id == platform_id)
        )
        all_pools = list(result.scalars().all())

        total = len(all_pools)
        healthy = sum(1 for p in all_pools if p.health_score > 0 and p.consecutive_failures < 5)
        rate_limited = sum(1 for p in all_pools if p.is_rate_limited())
        exhausted = sum(1 for p in all_pools if check_exhausted(p))
        total_credit = sum(p.credit_remaining for p in all_pools)
        avg_health = sum(p.health_score for p in all_pools) / total if total > 0 else 0.0

        return {
            "total": total,
            "healthy": healthy,
            "rate_limited": rate_limited,
            "exhausted": exhausted,
            "total_credit_remaining": total_credit,
            "avg_health_score": round(avg_health, 2),
        }

    async def get_credit_sync_candidates(self) -> list[CursorAccountPool]:
        """获取需要同步余额的候选账号（健康账号随机抽样）。

        Returns:
            候选账号池列表
        """
        result = await self._session.execute(
            select(CursorAccountPool)
            .join(Account)
            .options(selectinload(CursorAccountPool.account))
            .where(
                Account.platform_id == await get_platform_id(self._session),
                Account.status == AccountStatus.AVAILABLE,
                CursorAccountPool.health_score > 0,
            )
            .order_by(CursorAccountPool.last_success_at.desc())
            .limit(20),
        )
        return list(result.scalars().all())
