"""代理池分配服务.

提供代理 IP 分配、健康检测、成功率统计等功能。

分配策略：
- 按信用卡 billing_country 匹配代理
- 优先选择成功率高的代理
- 支持代理轮换
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from loguru import logger as log
from sqlalchemy import and_, desc, select, update

if TYPE_CHECKING:
    import redis.asyncio as redis
    from sqlalchemy.ext.asyncio import AsyncSession

from master.models.proxy_pool import ProxyPool


# =============================================================================
# 常量
# =============================================================================

PROXY_LOCK_PREFIX = "proxy:lock"
PROXY_LOCK_TTL = 60  # 代理锁定 TTL（秒）
MIN_SUCCESS_RATE = 0.5  # 最低可接受成功率


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class ProxyAllocationResult:
    """代理分配结果."""

    success: bool
    proxy_url: str | None = None
    proxy_id: int | None = None
    country: str | None = None
    region: str | None = None
    error_message: str | None = None


# =============================================================================
# ProxyService
# =============================================================================


class ProxyService:
    """代理池分配服务.

    功能：
    - 按地区分配代理
    - 代理健康检测
    - 成功率统计

    Usage:
        service = ProxyService(db, redis_client)
        result = await service.allocate_proxy(country="US", region="CA")
        if result.success:
            print(f"Got proxy: {result.proxy_url}")
    """

    def __init__(
        self,
        session: "AsyncSession",
        redis_client: "redis.Redis | None" = None,
    ) -> None:
        self._session = session
        self._redis = redis_client

    async def allocate_proxy(
        self,
        country: str | None = None,
        region: str | None = None,
        prefer_region: bool = True,
    ) -> ProxyAllocationResult:
        """分配一个代理 IP.

        优先级：
        1. 同国家同地区的代理
        2. 同国家的代理
        3. 任意可用代理

        Args:
            country: 目标国家代码 (如 US)
            region: 目标地区 (如 CA, NY)
            prefer_region: 是否优先匹配地区

        Returns:
            ProxyAllocationResult: 分配结果
        """
        try:
            # 构建查询条件
            base_conditions = [
                ProxyPool.is_active == True,  # noqa: E712
                ProxyPool.success_rate >= MIN_SUCCESS_RATE,
            ]

            # 尝试匹配同国家同地区
            if country and region and prefer_region:
                query = (
                    select(ProxyPool)
                    .where(and_(*base_conditions, ProxyPool.country == country, ProxyPool.region == region))
                    .order_by(desc(ProxyPool.success_rate), desc(ProxyPool.success_requests))
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                proxy = (await self._session.execute(query)).scalar_one_or_none()
                if proxy:
                    return self._build_result(proxy)

            # 尝试匹配同国家
            if country:
                query = (
                    select(ProxyPool)
                    .where(and_(*base_conditions, ProxyPool.country == country))
                    .order_by(desc(ProxyPool.success_rate), desc(ProxyPool.success_requests))
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                proxy = (await self._session.execute(query)).scalar_one_or_none()
                if proxy:
                    return self._build_result(proxy)

            # 使用任意可用代理
            query = (
                select(ProxyPool)
                .where(and_(*base_conditions))
                .order_by(desc(ProxyPool.success_rate), desc(ProxyPool.success_requests))
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            proxy = (await self._session.execute(query)).scalar_one_or_none()
            if proxy:
                return self._build_result(proxy)

            # 无可用代理
            return ProxyAllocationResult(
                success=False,
                error_message="No available proxy in pool",
            )

        except Exception as e:
            log.error(f"[ProxyService] 分配代理失败: {e}")
            return ProxyAllocationResult(
                success=False,
                error_message=str(e),
            )

    def _build_result(self, proxy: ProxyPool) -> ProxyAllocationResult:
        """构建分配结果."""
        return ProxyAllocationResult(
            success=True,
            proxy_url=proxy.url,
            proxy_id=proxy.id,
            country=proxy.country,
            region=proxy.region,
        )

    async def report_success(
        self,
        proxy_id: int,
        response_time_ms: int | None = None,
    ) -> None:
        """上报代理使用成功.

        Args:
            proxy_id: 代理 ID
            response_time_ms: 响应时间（毫秒）
        """
        try:
            proxy = await self._session.get(ProxyPool, proxy_id)
            if not proxy:
                return

            proxy.total_requests += 1
            proxy.success_requests += 1
            proxy.success_rate = proxy.success_requests / proxy.total_requests
            proxy.last_check_at = datetime.now(UTC)

            if response_time_ms:
                # 更新平均响应时间
                if proxy.avg_response_time_ms:
                    proxy.avg_response_time_ms = int(
                        (proxy.avg_response_time_ms + response_time_ms) / 2
                    )
                else:
                    proxy.avg_response_time_ms = response_time_ms

            await self._session.flush()

        except Exception as e:
            log.warning(f"[ProxyService] 上报成功失败: {e}")

    async def report_failure(
        self,
        proxy_id: int,
        reason: str | None = None,
    ) -> None:
        """上报代理使用失败.

        Args:
            proxy_id: 代理 ID
            reason: 失败原因
        """
        try:
            proxy = await self._session.get(ProxyPool, proxy_id)
            if not proxy:
                return

            proxy.total_requests += 1
            proxy.success_rate = proxy.success_requests / proxy.total_requests
            proxy.last_check_at = datetime.now(UTC)

            # 如果成功率过低，自动禁用
            if proxy.total_requests >= 10 and proxy.success_rate < 0.3:
                proxy.is_active = False
                log.warning(
                    f"[ProxyService] 代理 {proxy.id} 成功率过低 ({proxy.success_rate:.2%})，已禁用"
                )

            await self._session.flush()

        except Exception as e:
            log.warning(f"[ProxyService] 上报失败失败: {e}")

    async def check_health(
        self,
        proxy_id: int,
        test_url: str = "https://api.ipify.org?format=json",
        timeout_seconds: int = 10,
    ) -> bool:
        """检测代理健康状态.

        Args:
            proxy_id: 代理 ID
            test_url: 测试 URL
            timeout_seconds: 超时时间

        Returns:
            bool: 是否健康
        """
        import httpx

        try:
            proxy = await self._session.get(ProxyPool, proxy_id)
            if not proxy:
                return False

            start_time = time.time()

            async with httpx.AsyncClient(
                proxy=proxy.url,
                timeout=timeout_seconds,
            ) as client:
                response = await client.get(test_url)
                response_time_ms = int((time.time() - start_time) * 1000)

                if response.status_code == 200:
                    await self.report_success(proxy_id, response_time_ms)
                    return True
                else:
                    await self.report_failure(proxy_id, f"HTTP {response.status_code}")
                    return False

        except Exception as e:
            await self.report_failure(proxy_id, str(e))
            return False

    async def batch_check_health(
        self,
        limit: int = 100,
        only_active: bool = True,
    ) -> dict[str, int]:
        """批量检测代理健康状态.

        Args:
            limit: 最大检测数量
            only_active: 仅检测活跃代理

        Returns:
            dict: 检测统计
        """
        conditions = []
        if only_active:
            conditions.append(ProxyPool.is_active == True)  # noqa: E712

        query = select(ProxyPool).where(and_(*conditions)).limit(limit)
        proxies = (await self._session.execute(query)).scalars().all()

        stats = {"total": len(proxies), "healthy": 0, "unhealthy": 0}

        for proxy in proxies:
            is_healthy = await self.check_health(proxy.id)
            if is_healthy:
                stats["healthy"] += 1
            else:
                stats["unhealthy"] += 1

        await self._session.commit()
        return stats

    async def add_proxy(
        self,
        url: str,
        protocol: str = "socks5",
        country: str | None = None,
        region: str | None = None,
        city: str | None = None,
    ) -> ProxyPool:
        """添加代理到池中.

        Args:
            url: 代理 URL
            protocol: 协议类型
            country: 国家代码
            region: 地区
            city: 城市

        Returns:
            ProxyPool: 新建的代理记录
        """
        proxy = ProxyPool(
            url=url,
            protocol=protocol,
            country=country,
            region=region,
            city=city,
            is_active=True,
            success_rate=1.0,
        )
        self._session.add(proxy)
        await self._session.flush()
        await self._session.refresh(proxy)

        log.info(
            f"[ProxyService] 添加代理: id={proxy.id}, country={country}, region={region}"
        )
        return proxy

    async def remove_proxy(self, proxy_id: int) -> bool:
        """移除代理.

        Args:
            proxy_id: 代理 ID

        Returns:
            bool: 是否成功
        """
        proxy = await self._session.get(ProxyPool, proxy_id)
        if not proxy:
            return False

        await self._session.delete(proxy)
        await self._session.flush()

        log.info(f"[ProxyService] 移除代理: id={proxy_id}")
        return True

    async def get_stats(self) -> dict[str, Any]:
        """获取代理池统计信息.

        Returns:
            dict: 统计信息
        """
        from sqlalchemy import func

        # 总数
        total_query = select(func.count(ProxyPool.id))
        total = (await self._session.execute(total_query)).scalar() or 0

        # 活跃数
        active_query = select(func.count(ProxyPool.id)).where(
            ProxyPool.is_active == True  # noqa: E712
        )
        active = (await self._session.execute(active_query)).scalar() or 0

        # 按国家统计
        country_query = (
            select(ProxyPool.country, func.count(ProxyPool.id))
            .where(ProxyPool.is_active == True)  # noqa: E712
            .group_by(ProxyPool.country)
        )
        country_stats = dict(
            (await self._session.execute(country_query)).all()
        )

        # 平均成功率
        avg_query = select(func.avg(ProxyPool.success_rate)).where(
            ProxyPool.is_active == True  # noqa: E712
        )
        avg_success_rate = (await self._session.execute(avg_query)).scalar() or 0

        return {
            "total": total,
            "active": active,
            "inactive": total - active,
            "by_country": country_stats,
            "avg_success_rate": round(float(avg_success_rate), 3),
        }


# =============================================================================
# 便捷函数
# =============================================================================


async def get_proxy_for_task(
    session: "AsyncSession",
    credit_card_id: int | None = None,
    email_asset_id: int | None = None,
) -> ProxyAllocationResult:
    """为任务获取代理的便捷函数.

    优先级：
    1. EmailAsset 关联的代理
    2. 信用卡 billing_country 匹配的代理
    3. 任意可用代理

    Args:
        session: 数据库会话
        credit_card_id: 信用卡 ID
        email_asset_id: 邮箱资产 ID

    Returns:
        ProxyAllocationResult: 分配结果
    """
    # 优先使用 EmailAsset 关联的代理
    if email_asset_id:
        from master.models.email_asset import EmailAsset

        email_asset = await session.get(EmailAsset, email_asset_id)
        if email_asset and email_asset.proxy_url:
            return ProxyAllocationResult(
                success=True,
                proxy_url=email_asset.proxy_url,
            )

    # 使用信用卡地区匹配代理
    if credit_card_id:
        from master.models.credit_card import CreditCard

        card = await session.get(CreditCard, credit_card_id)
        if card and card.billing_country:
            service = ProxyService(session)
            return await service.allocate_proxy(country=card.billing_country)

    # 使用任意可用代理
    service = ProxyService(session)
    return await service.allocate_proxy()