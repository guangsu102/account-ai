"""信用卡 BIN 跨平台熔断器 (CardBINCircuitBreaker).

设计原则（Phase 3 Task 3）：
  - 触发条件：任意平台（Cursor / Windsurf）绑卡被拒事件
  - 熔断阈值：同一 card_bin 累计失败 3 次
  - 冷却时间：30 分钟（防止频繁触发）
  - 影响范围：将该 BIN 的所有卡片状态置为 BLOCKED

跨平台设计：
  - card_bin 是卡组织分配的 BIN，跨所有平台通用
  - 因此熔断逻辑在 credit_cards 表层面处理，与 platform_id 无关
  - 失败记录存储在 credit_cards 表的 fail_count / last_fail_at 字段
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from master.core.database import async_session_maker
from master.models.credit_card import CreditCard
from master.models.enums import CreditCardStatus


# =============================================================================
# 常量配置
# =============================================================================

# 熔断阈值：同一 BIN 失败超过此次数触发熔断
CIRCUIT_BREAKER_THRESHOLD = 3

# 冷却时间（分钟）：熔断后的冷却期内不累加失败计数
CIRCUIT_BREAKER_COOLDOWN_MINUTES = 30


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class CircuitBreakerResult:
    """熔断器检测结果."""

    triggered: bool
    card_bin: str
    total_failures: int
    threshold: int
    cooldown_until: datetime | None
    message: str


@dataclass
class RejectionRecord:
    """一次绑卡被拒记录."""

    card_bin: str
    card_id: int | None
    reason: str | None
    timestamp: datetime


# =============================================================================
# CardBINCircuitBreaker
# =============================================================================


class CardBINCircuitBreaker:
    """信用卡 BIN 跨平台熔断器.

    在任意平台的绑卡被拒事件触发时，累加对应 BIN 的失败计数。
    当失败计数达到阈值（默认 3），将该 BIN 的所有卡片标记为 BLOCKED。

    使用示例:
        breaker = CardBINCircuitBreaker()
        result = await breaker.record_card_rejection("411111", card_id=123)
        if result.triggered:
            print(f"BIN {result.card_bin} has been circuit-broken!")
    """

    def __init__(
        self,
        threshold: int = CIRCUIT_BREAKER_THRESHOLD,
        cooldown_minutes: int = CIRCUIT_BREAKER_COOLDOWN_MINUTES,
    ) -> None:
        """初始化熔断器.

        Args:
            threshold: 熔断阈值（默认 3）
            cooldown_minutes: 冷却时间（分钟，默认 30）
        """
        self.threshold = threshold
        self.cooldown_minutes = cooldown_minutes

    async def record_card_rejection(
        self,
        card_bin: str,
        card_id: int | None = None,
        reason: str | None = None,
    ) -> CircuitBreakerResult:
        """记录一次绑卡被拒事件，触发熔断检测.

        Args:
            card_bin: 卡头前 6 位（如 "411111"）
            card_id: 失败的卡片 ID（用于记录，可为 None）
            reason: 失败原因（如 "declined", "invalid_cvv"）

        Returns:
            CircuitBreakerResult: 包含触发状态、该 BIN 累计失败次数、是否已熔断
        """
        async with async_session_maker() as db:
            from sqlalchemy import and_

            now = datetime.now(UTC)
            cooldown_until = now - timedelta(minutes=self.cooldown_minutes)

            # ── 查询该 BIN 的当前失败计数 ────────────────────
            result = await db.execute(
                select(CreditCard)
                .where(CreditCard.card_bin == card_bin)
                .order_by(CreditCard.id)
                .limit(1)
            )
            card = result.scalar_one_or_none()

            current_fail_count = card.fail_count if card else 0
            last_fail = card.last_fail_at if card else None

            # ── 冷却期判断 ──────────────────────────────────
            # 如果距上次失败已超过冷却时间，重置计数
            in_cooldown = (
                last_fail is not None
                and last_fail > cooldown_until
            )

            if in_cooldown:
                # 冷却期内：只记录，不累加（避免频繁触发）
                return CircuitBreakerResult(
                    triggered=False,
                    card_bin=card_bin,
                    total_failures=current_fail_count,
                    threshold=self.threshold,
                    cooldown_until=last_fail + timedelta(minutes=self.cooldown_minutes) if last_fail else None,
                    message=f"BIN {card_bin} in cooldown period, failure not counted",
                )

            # ── 累加失败计数 ────────────────────────────────
            new_fail_count = current_fail_count + 1

            # 更新所有该 BIN 的卡片失败记录
            await db.execute(
                update(CreditCard)
                .where(CreditCard.card_bin == card_bin)
                .values(
                    fail_count=new_fail_count,
                    last_fail_at=now,
                )
            )

            # ── 判断是否触发熔断 ───────────────────────────
            triggered = new_fail_count >= self.threshold

            if triggered:
                await self._trigger_circuit_break(db, card_bin, now)
                await db.commit()

            return CircuitBreakerResult(
                triggered=triggered,
                card_bin=card_bin,
                total_failures=new_fail_count,
                threshold=self.threshold,
                cooldown_until=now + timedelta(minutes=self.cooldown_minutes),
                message=(
                    f"BIN {card_bin} circuit-broken! "
                    f"Total failures: {new_fail_count}/{self.threshold}"
                    if triggered
                    else f"BIN {card_bin} failure recorded. ({new_fail_count}/{self.threshold})"
                ),
            )

    async def _trigger_circuit_break(
        self,
        db,
        card_bin: str,
        now: datetime,
    ) -> None:
        """触发熔断：将该 BIN 的所有卡片置为 BLOCKED.

        Args:
            db: 数据库会话
            card_bin: 卡头前 6 位
            now: 当前时间
        """
        await db.execute(
            update(CreditCard)
            .where(
                CreditCard.card_bin == card_bin,
                CreditCard.status.in_(
                    [CreditCardStatus.AVAILABLE, CreditCardStatus.IN_USE]
                ),
            )
            .values(status=CreditCardStatus.BLOCKED)
        )

    async def is_bin_blocked(self, card_bin: str) -> bool:
        """检查某个 BIN 是否已被熔断封锁.

        Args:
            card_bin: 卡头前 6 位

        Returns:
            bool: 该 BIN 是否已被封锁
        """
        async with async_session_maker() as db:
            from sqlalchemy import select

            result = await db.execute(
                select(CreditCard.fail_count)
                .where(CreditCard.card_bin == card_bin)
                .limit(1)
            )
            fail_count = result.scalar_one_or_none()

            if fail_count is None:
                return False

            return fail_count >= self.threshold

    async def reset_bin(self, card_bin: str) -> int:
        """重置某个 BIN 的熔断状态（手动解封）。

        Args:
            card_bin: 卡头前 6 位

        Returns:
            int: 解封的卡片数量
        """
        async with async_session_maker() as db:
            from sqlalchemy import and_, update

            result = await db.execute(
                update(CreditCard)
                .where(
                    CreditCard.card_bin == card_bin,
                    CreditCard.status == CreditCardStatus.BLOCKED,
                )
                .values(
                    status=CreditCardStatus.AVAILABLE,
                    fail_count=0,
                    last_fail_at=None,
                )
                .returning(CreditCard.id)
            )
            updated_rows = result.rowcount
            await db.commit()
            return updated_rows or 0

    def __repr__(self) -> str:
        return (
            f"<CardBINCircuitBreaker(threshold={self.threshold}, "
            f"cooldown={self.cooldown_minutes}min)>"
        )


# 全局单例
_card_breaker: CardBINCircuitBreaker | None = None


def get_card_breaker() -> CardBINCircuitBreaker:
    """获取 CardBINCircuitBreaker 全局实例."""
    global _card_breaker
    if _card_breaker is None:
        _card_breaker = CardBINCircuitBreaker()
    return _card_breaker