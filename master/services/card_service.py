"""信用卡资产管理服务.

职责：
  - 查询和分配可用信用卡（支持 REQUIRE_CARD 策略）
  - 同一 card_bin 跨平台熔断检查
  - 虚拟卡平台 API 对接（抽象 Provider 接口）
  - 卡片状态管理（AVAILABLE / IN_USE / USED / BLOCKED）

设计要点：
  - 敏感数据（卡号、CVV）仅在容器内存中使用，不持久化
  - 卡片分配使用事务锁，防止一卡多用
  - VIRTUAL_CARD_API 来源的卡片由 Provider 自动补充库存
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from loguru import logger as log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.models.credit_card import CardInfo, CreditCard
from master.models.enums import CardSource, CreditCardStatus

if TYPE_CHECKING:
    from master.models.enums import UpgradeStrategy


# =============================================================================
# 虚拟卡 Provider 抽象接口
# =============================================================================


class VirtualCardProvider(ABC):
    """虚拟卡平台抽象接口.

    各平台实现此类，对接具体的虚拟卡 API。
    实现类注册到 CARD_PROVIDERS 映射表，通过 source 名称路由。
    """

    @abstractmethod
    async def create_card(
        self,
        *,
        currency: str = "USD",
        amount: float = 10.0,
        metadata: dict | None = None,
    ) -> dict:
        """创建虚拟卡.

        Args:
            currency: 货币类型
            amount: 预授权金额
            metadata: 额外元数据

        Returns:
            dict: 包含 card_number, expiry, cvv, external_id 等字段

        Raises:
            VirtualCardAPIError: API 调用失败
        """
        ...

    @abstractmethod
    async def deactivate_card(self, external_id: str) -> bool:
        """销毁虚拟卡.

        Args:
            external_id: 虚拟卡平台返回的外部 ID

        Returns:
            bool: 成功返回 True
        """
        ...

    @abstractmethod
    async def get_balance(self, external_id: str) -> float:
        """查询卡片余额.

        Args:
            external_id: 虚拟卡平台返回的外部 ID

        Returns:
            float: 当前余额
        """
        ...


class VirtualCardAPIError(Exception):
    """虚拟卡 API 调用异常."""


# =============================================================================
# 卡片分配结果
# =============================================================================


@dataclass
class CardAllocationResult:
    """卡片分配结果."""

    card_id: int
    card_info: CardInfo
    success: bool
    reason: str | None = None


@dataclass
class CardInventoryStatus:
    """卡片库存状态."""

    platform_key: str
    source: str
    available_count: int
    in_use_count: int
    blocked_count: int
    expired_count: int
    total_count: int


# =============================================================================
# CardService 核心服务
# =============================================================================


class CardService:
    """信用卡资产管理服务.

    Usage:
        service = CardService(db, fernet)
        result = await service.get_card_for_task(platform_id=1)
        if result.success:
            card_info = result.card_info  # CardInfo 明文
    """

    def __init__(self, db: AsyncSession, fernet) -> None:
        """初始化卡片服务.

        Args:
            db: 异步数据库会话
            fernet: cryptography.fernet.Fernet 加密实例
        """
        self._db = db
        self._fernet = fernet

    async def get_card_for_task(
        self,
        platform_id: int,
        *,
        strategy: "UpgradeStrategy | str" = "REQUIRE_CARD",
    ) -> CardAllocationResult | None:
        """为任务分配一张可用信用卡.

        分配策略：
        1. 查询 AVAILABLE 状态且未过期的卡片
        2. 排除 BLOCKED 状态的 card_bin（跨平台熔断保护）
        3. 排除已分配给其他任务（IN_USE）的卡片
        4. 分配成功后更新 status → IN_USE

        Args:
            platform_id: 平台配置 ID
            strategy: 权益策略（仅为 REQUIRE_CARD 时才分配卡片）

        Returns:
            CardAllocationResult | None: 分配成功返回 CardInfo 明文，失败返回 None
        """
        # 非 REQUIRE_CARD 策略不分配卡片
        strategy_val = str(strategy) if hasattr(strategy, "value") else strategy
        if strategy_val != "REQUIRE_CARD":
            return None

        now = datetime.now(UTC)

        # 子查询：排除已熔断的 card_bin
        blocked_bins_subq = (
            select(CreditCard.card_bin)
            .where(CreditCard.status == CreditCardStatus.BLOCKED)
            .distinct()
        )

        # 查询可用卡片
        query = (
            select(CreditCard)
            .where(
                CreditCard.status == CreditCardStatus.AVAILABLE,
                CreditCard.expires_at > now,
                CreditCard.card_bin.not_in(blocked_bins_subq),
            )
            .order_by(CreditCard.fail_count.asc(), CreditCard.created_at.asc())
            .limit(1)
        )

        card = (await self._db.execute(query)).scalar_one_or_none()

        if not card:
            log.warning(
                f"[CardService] No available card for platform_id={platform_id} "
                f"(all blocked or expired)"
            )
            return None

        # 分配：更新状态为 IN_USE
        card.status = CreditCardStatus.IN_USE

        # 记录分配时间（用于超时释放）
        card.last_fail_at = now

        await self._db.flush()

        # 解密卡片明文（用于传递给 Worker）
        card_info = card.decrypt_card_info(self._fernet)

        log.info(
            f"[CardService] Card allocated: card_id={card.id} "
            f"last_four={card.last_four} for platform_id={platform_id}"
        )

        return CardAllocationResult(
            card_id=card.id,
            card_info=card_info,
            success=True,
        )

    async def release_card(self, card_id: int) -> bool:
        """释放卡片回 AVAILABLE 状态（任务失败时调用）.

        Args:
            card_id: 卡片 ID

        Returns:
            bool: 是否成功释放
        """
        card = await self._db.get(CreditCard, card_id)
        if not card:
            log.warning(f"[CardService] release_card: card_id={card_id} not found")
            return False

        if card.status == CreditCardStatus.IN_USE:
            card.status = CreditCardStatus.AVAILABLE
            log.info(
                f"[CardService] Card released: card_id={card_id} last_four={card.last_four}"
            )
            return True

        log.debug(
            f"[CardService] release_card: card_id={card_id} "
            f"status={card.status} (skip)"
        )
        return False

    async def mark_card_used(self, card_id: int) -> bool:
        """标记卡片为已使用（绑卡成功时调用）.

        Args:
            card_id: 卡片 ID

        Returns:
            bool: 是否成功
        """
        card = await self._db.get(CreditCard, card_id)
        if not card:
            log.warning(f"[CardService] mark_card_used: card_id={card_id} not found")
            return False

        card.status = CreditCardStatus.USED
        log.info(
            f"[CardService] Card marked USED: card_id={card_id} last_four={card.last_four}"
        )
        return True

    async def mark_card_failed(self, card_id: int) -> bool:
        """标记卡片为失败（绑卡被拒时调用）.

        触发熔断器检查同一 BIN 的累计失败次数。

        Args:
            card_id: 卡片 ID

        Returns:
            bool: 是否触发熔断
        """
        from master.services.card_circuit_breaker import get_card_breaker

        card = await self._db.get(CreditCard, card_id)
        if not card:
            return False

        card.fail_count += 1
        card.last_fail_at = datetime.now(UTC)

        breaker = get_card_breaker()
        result = await breaker.record_card_rejection(
            card_bin=card.card_bin,
            card_id=card.id,
        )

        if result.triggered:
            # 熔断：同一 BIN 下所有卡片置为 BLOCKED
            await self._block_cards_by_bin(card.card_bin, exclude_id=card.id)
            card.status = CreditCardStatus.BLOCKED
            log.warning(
                f"[CardService] BIN {card.card_bin} circuit broken: "
                f"{result.total_failures} failures, {result.blocked_count} cards blocked"
            )
        else:
            # 未触发熔断，降级为 AVAILABLE 供重试
            card.status = CreditCardStatus.AVAILABLE
            log.info(
                f"[CardService] Card failed (not broken): card_id={card_id} "
                f"fail_count={card.fail_count}"
            )

        return result.triggered

    async def _block_cards_by_bin(
        self,
        card_bin: str,
        exclude_id: int,
    ) -> int:
        """将同一 BIN 的所有卡片置为 BLOCKED（熔断时调用）.

        Args:
            card_bin: 卡 BIN
            exclude_id: 排除的卡片 ID（已标记失败的卡片单独处理）

        Returns:
            int: 被阻塞的卡片数量
        """
        result = await self._db.execute(
            update(CreditCard)
            .where(
                CreditCard.card_bin == card_bin,
                CreditCard.id != exclude_id,
                CreditCard.status.in_(
                    [CreditCardStatus.AVAILABLE, CreditCardStatus.IN_USE]
                ),
            )
            .values(status=CreditCardStatus.BLOCKED)
        )
        return result.rowcount

    async def get_inventory_status(
        self,
        platform_key: str | None = None,
        source: str | None = None,
    ) -> CardInventoryStatus:
        """查询卡片库存状态.

        Args:
            platform_key: 按平台过滤（可选，暂未实现平台关联）
            source: 按来源过滤 (MANUAL / VIRTUAL_CARD_API)

        Returns:
            CardInventoryStatus: 库存统计
        """
        conditions = []
        if source:
            conditions.append(CreditCard.source == source)

        base = select(CreditCard).where(*conditions) if conditions else select(CreditCard)
        result = await self._db.execute(base)
        all_cards = result.scalars().all()

        now = datetime.now(UTC)
        counts = {
            "available": 0,
            "in_use": 0,
            "blocked": 0,
            "expired": 0,
            "total": len(all_cards),
        }
        for card in all_cards:
            if card.status == CreditCardStatus.BLOCKED:
                counts["blocked"] += 1
            elif card.status == CreditCardStatus.IN_USE:
                counts["in_use"] += 1
            elif card.status == CreditCardStatus.AVAILABLE:
                if card.expires_at <= now:
                    counts["expired"] += 1
                else:
                    counts["available"] += 1

        return CardInventoryStatus(
            platform_key=platform_key or "all",
            source=source or "all",
            available_count=counts["available"],
            in_use_count=counts["in_use"],
            blocked_count=counts["blocked"],
            expired_count=counts["expired"],
            total_count=counts["total"],
        )

    def __repr__(self) -> str:
        return f"<CardService(db={self._db})>"


# =============================================================================
# 全局 Provider 注册表
# =============================================================================

CARD_PROVIDERS: dict[str, type[VirtualCardProvider]] = {}


def register_card_provider(source: str) -> callable:
    """装饰器：注册虚拟卡 Provider.

    Usage:
        @register_card_provider("dubfo")
        class DubfoProvider(VirtualCardProvider):
            ...
    """
    def decorator(cls: type[VirtualCardProvider]) -> type[VirtualCardProvider]:
        CARD_PROVIDERS[source] = cls
        return cls
    return decorator


def get_card_provider(source: str) -> VirtualCardProvider | None:
    """获取指定来源的虚拟卡 Provider.

    Args:
        source: Provider 标识 (如 "dubfo", "nebus")

    Returns:
        Provider 实例（未注册来源返回 None）
    """
    cls = CARD_PROVIDERS.get(source)
    if cls is None:
        return None
    return cls()
