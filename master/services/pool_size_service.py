"""统一账号池大小查询服务 (PoolSizeService).

Phase 9: 自动账号池补充

提供跨平台（Cursor / Windsurf）的统一池大小查询接口，
同时返回可用账号数、健康账号数、是否低于阈值等统计信息。
被 PoolReplenishmentScheduler 和 pool_config API 共同依赖。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.logging import log

if TYPE_CHECKING:
    from master.models.platform_config import PlatformConfig


@dataclass
class PoolSizeStats:
    """账号池规模统计."""

    platform_key: str
    available_count: int  # Account.status=AVAILABLE 的账号数（与池表 JOIN）
    healthy_count: int  # health_score >= 80 的账号数
    total_count: int  # 该平台下所有账号总数
    healthy_ratio: float  # 健康账号占比
    need_replenishment: bool  # available_count < pool_min_size
    pool_min_size: int
    pool_max_size: int
    pool_enabled: bool


class PoolSizeService:
    """统一账号池大小查询服务.

    同时支持 Cursor（cursor_account_pools）和 Windsurf（windsurf_account_pools）平台。
    可用账号 = Account.status=AVAILABLE 且池表 health_score > 0。

    Usage:
        service = PoolSizeService(session)
        stats = await service.get_pool_stats("cursor", pool_min_size=5)
        if stats.need_replenishment:
            ...
    """

    def __init__(self, session: AsyncSession) -> None:
        """初始化查询服务.

        Args:
            session: 异步数据库会话
        """
        self._db = session

    async def get_pool_stats(
        self,
        platform_key: str,
        pool_min_size: int = 5,
    ) -> PoolSizeStats:
        """获取指定平台的池规模统计.

        Args:
            platform_key: 平台标识 (cursor / windsurf)
            pool_min_size: 池最小保持数量（默认 5）

        Returns:
            PoolSizeStats: 包含可用数、健康数、是否需要补号等信息
        """
        if platform_key == "cursor":
            return await self._cursor_pool_stats(pool_min_size)
        elif platform_key == "windsurf":
            return await self._windsurf_pool_stats(pool_min_size)
        else:
            log.warning(f"[PoolSizeService] Unknown platform_key: {platform_key}")
            return PoolSizeStats(
                platform_key=platform_key,
                available_count=0,
                healthy_count=0,
                total_count=0,
                healthy_ratio=0.0,
                need_replenishment=False,
                pool_min_size=pool_min_size,
                pool_max_size=100,
                pool_enabled=False,
            )

    async def get_available_count(self, platform_key: str) -> int:
        """快速获取指定平台的可用账号数（供调度器轮询使用）.

        Args:
            platform_key: 平台标识 (cursor / windsurf)

        Returns:
            int: AVAILABLE 且 health_score > 0 的账号数
        """
        stats = await self.get_pool_stats(platform_key, pool_min_size=0)
        return stats.available_count

    async def _cursor_pool_stats(self, pool_min_size: int) -> PoolSizeStats:
        """查询 Cursor 平台的池规模统计."""
        from sqlalchemy import select

        from master.models import Account, CursorAccountPool, PlatformConfig
        from master.models.enums import AccountStatus, PlatformStatus

        # 查找 platform_id
        p_row = (
            await self._db.execute(
                select(PlatformConfig.id).where(
                    PlatformConfig.platform_key == "cursor",
                    PlatformConfig.status == PlatformStatus.ENABLED,
                )
            )
        ).scalar_one_or_none()
        if not p_row:
            return PoolSizeStats(
                platform_key="cursor",
                available_count=0,
                healthy_count=0,
                total_count=0,
                healthy_ratio=0.0,
                need_replenishment=False,
                pool_min_size=pool_min_size,
                pool_max_size=100,
                pool_enabled=False,
            )
        platform_id = p_row

        # AVAILABLE 账号数（JOIN 池表，过滤 health_score > 0）
        available_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .join(CursorAccountPool, Account.id == CursorAccountPool.account_id)
            .where(
                Account.platform_id == platform_id,
                Account.status == AccountStatus.AVAILABLE,
                CursorAccountPool.health_score > 0,
            )
        )
        available_count = (await self._db.execute(available_q)).scalar() or 0

        # 健康账号数（health_score >= 80）
        healthy_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .join(CursorAccountPool, Account.id == CursorAccountPool.account_id)
            .where(
                Account.platform_id == platform_id,
                Account.status == AccountStatus.AVAILABLE,
                CursorAccountPool.health_score >= 80,
            )
        )
        healthy_count = (await self._db.execute(healthy_q)).scalar() or 0

        # 平台下所有账号总数
        total_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .where(Account.platform_id == platform_id)
        )
        total_count = (await self._db.execute(total_q)).scalar() or 0

        healthy_ratio = round(healthy_count / available_count, 4) if available_count > 0 else 0.0

        return PoolSizeStats(
            platform_key="cursor",
            available_count=available_count,
            healthy_count=healthy_count,
            total_count=total_count,
            healthy_ratio=healthy_ratio,
            need_replenishment=available_count < pool_min_size,
            pool_min_size=pool_min_size,
            pool_max_size=100,
            pool_enabled=True,
        )

    async def _windsurf_pool_stats(self, pool_min_size: int) -> PoolSizeStats:
        """查询 Windsurf 平台的池规模统计."""
        from sqlalchemy import select

        from master.models import Account, PlatformConfig, WindsurfAccountPool
        from master.models.enums import AccountStatus, PlatformStatus

        # 查找 platform_id
        p_row = (
            await self._db.execute(
                select(PlatformConfig.id).where(
                    PlatformConfig.platform_key == "windsurf",
                    PlatformConfig.status == PlatformStatus.ENABLED,
                )
            )
        ).scalar_one_or_none()
        if not p_row:
            return PoolSizeStats(
                platform_key="windsurf",
                available_count=0,
                healthy_count=0,
                total_count=0,
                healthy_ratio=0.0,
                need_replenishment=False,
                pool_min_size=pool_min_size,
                pool_max_size=100,
                pool_enabled=False,
            )
        platform_id = p_row

        # AVAILABLE 账号数（JOIN 池表，过滤 health_score > 0）
        available_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .join(WindsurfAccountPool, Account.id == WindsurfAccountPool.account_id)
            .where(
                Account.platform_id == platform_id,
                Account.status == AccountStatus.AVAILABLE,
                WindsurfAccountPool.health_score > 0,
            )
        )
        available_count = (await self._db.execute(available_q)).scalar() or 0

        # 健康账号数（health_score >= 80）
        healthy_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .join(WindsurfAccountPool, Account.id == WindsurfAccountPool.account_id)
            .where(
                Account.platform_id == platform_id,
                Account.status == AccountStatus.AVAILABLE,
                WindsurfAccountPool.health_score >= 80,
            )
        )
        healthy_count = (await self._db.execute(healthy_q)).scalar() or 0

        # 平台下所有账号总数
        total_q = (
            select(func.count(Account.id))
            .select_from(Account)
            .where(Account.platform_id == platform_id)
        )
        total_count = (await self._db.execute(total_q)).scalar() or 0

        healthy_ratio = round(healthy_count / available_count, 4) if available_count > 0 else 0.0

        return PoolSizeStats(
            platform_key="windsurf",
            available_count=available_count,
            healthy_count=healthy_count,
            total_count=total_count,
            healthy_ratio=healthy_ratio,
            need_replenishment=available_count < pool_min_size,
            pool_min_size=pool_min_size,
            pool_max_size=100,
            pool_enabled=True,
        )
