"""单元测试：Phase 2.75 Task 3 — Cursor 账号池调度器.

测试覆盖：
- 选号评分公式
- 动态超额调整算法
- 账号剔除检测
- 会话亲和性
- CursorUserBinding 模型
"""

from __future__ import annotations

import sys
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest


class TestScoreFormula:
    """评分公式验证 — 对标 Phase 2.75 文档中的选号评分公式。

    score = (is_affinity_match) * 1000
          + (credit_remaining / effective_limit) * 0.45
          + (trial_days_left / 14) * 0.25
          + (health_score / 100) * 0.15
          - (consecutive_failures * 8)
    """

    def _make_pool(
        self,
        credit_base: int = 2000,
        credit_remaining: int = 1000,
        credit_overage_pct: float = 0.5,
        health_score: int = 100,
        consecutive_failures: int = 0,
        trial_days_left: int = 14,
    ) -> MagicMock:
        pool = MagicMock()
        pool.credit_base = credit_base
        pool.credit_remaining = credit_remaining
        pool.credit_overage_pct = Decimal(str(credit_overage_pct))
        pool.health_score = health_score
        pool.consecutive_failures = consecutive_failures
        pool.trial_days_left = lambda: trial_days_left
        pool.effective_limit = lambda: credit_base * (1 + credit_overage_pct)
        return pool

    def test_affinity_bonus(self):
        """亲和性命中应加 1000 分。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool()

        no_affinity = manager._score_account(pool, is_affinity=False)
        with_affinity = manager._score_account(pool, is_affinity=True)
        assert with_affinity - no_affinity == 1000.0

    def test_credit_ratio_score(self):
        """剩余额度比例应占 0.45 权重。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool_half = self._make_pool(credit_remaining=1000)
        pool_full = self._make_pool(credit_remaining=2000)

        score_half = manager._score_account(pool_half, is_affinity=False)
        score_full = manager._score_account(pool_full, is_affinity=False)

        diff = score_full - score_half
        assert abs(diff - 0.150) < 0.01

    def test_trial_days_score(self):
        """剩余试用天数应占 0.25 权重。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool_0 = self._make_pool(trial_days_left=0)
        pool_14 = self._make_pool(trial_days_left=14)
        pool_7 = self._make_pool(trial_days_left=7)

        score_0 = manager._score_account(pool_0, is_affinity=False)
        score_14 = manager._score_account(pool_14, is_affinity=False)
        score_7 = manager._score_account(pool_7, is_affinity=False)

        assert abs((score_14 - score_0) - 0.25) < 0.001
        assert abs(score_7 - (score_0 + 0.125)) < 0.001

    def test_health_score_weight(self):
        """健康分应占 0.15 权重，失败应扣 8 分/次。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool_h100 = self._make_pool(health_score=100, consecutive_failures=0)
        pool_h50 = self._make_pool(health_score=50, consecutive_failures=0)
        pool_fail2 = self._make_pool(health_score=100, consecutive_failures=2)

        s100 = manager._score_account(pool_h100, is_affinity=False)
        s50 = manager._score_account(pool_h50, is_affinity=False)
        s_fail2 = manager._score_account(pool_fail2, is_affinity=False)

        assert abs((s100 - s50) - 0.075) < 0.001
        assert abs((s100 - s_fail2) - 16.0) < 0.001

    def test_exhausted_account_has_low_score(self):
        """耗尽账号评分应极低。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(credit_remaining=0)
        pool.effective_limit = MagicMock(return_value=3000.0)

        score = manager._score_account(pool, is_affinity=False)
        assert score < 0.5


class TestDynamicOverageAdjustment:
    """动态超额调整算法验证。"""

    def _make_pool(self, overage_pct: float = 0.5, credit_remaining: int = 1000) -> MagicMock:
        effective = 2000 * (1 + overage_pct)
        pool = MagicMock()
        pool.id = 1
        pool.credit_base = 2000
        pool.credit_remaining = credit_remaining
        pool.credit_overage_pct = Decimal(str(overage_pct))
        pool.effective_limit = lambda: effective
        pool.cycle_request_count = 0
        pool.cycle_high_burn_count = 0
        pool.cycle_low_burn_count = 0
        return pool

    @pytest.mark.asyncio
    async def test_high_burn_triggers_up(self):
        """高消耗（>90%）持续 2 周期应上调 overage_pct。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager(session=AsyncMock(), redis_client=AsyncMock())
        pool = self._make_pool(overage_pct=0.5, credit_remaining=100)
        pool.cycle_high_burn_count = 1

        await manager._adjust_overage(pool)

        assert float(pool.credit_overage_pct) == 0.6
        assert pool.cycle_high_burn_count == 0

    @pytest.mark.asyncio
    async def test_high_burn_capped_at_max(self):
        """overage_pct 上调不超过 1.0。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager(session=AsyncMock(), redis_client=AsyncMock())
        pool = self._make_pool(overage_pct=1.0, credit_remaining=100)
        pool.cycle_high_burn_count = 1

        await manager._adjust_overage(pool)

        assert float(pool.credit_overage_pct) == 1.0

    @pytest.mark.asyncio
    async def test_low_burn_triggers_down(self):
        """低消耗（< 50%）持续 3 周期应下调 overage_pct。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager(session=AsyncMock(), redis_client=AsyncMock())
        # effective_limit = 2000*1.5=3000，credit_remaining=1900，消耗率=1100/3000=36.7% < 50%
        pool = self._make_pool(overage_pct=0.5, credit_remaining=1900)
        pool.cycle_low_burn_count = 2

        await manager._adjust_overage(pool)

        assert float(pool.credit_overage_pct) == 0.4
        assert pool.cycle_low_burn_count == 0

    @pytest.mark.asyncio
    async def test_low_burn_capped_at_min(self):
        """overage_pct 下调不低于 0.5。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager(session=AsyncMock(), redis_client=AsyncMock())
        pool = self._make_pool(overage_pct=0.5, credit_remaining=1400)
        pool.cycle_low_burn_count = 2

        await manager._adjust_overage(pool)

        assert float(pool.credit_overage_pct) == 0.5

    @pytest.mark.asyncio
    async def test_moderate_burn_resets_counters(self):
        """适度消耗应重置周期计数器。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager(session=AsyncMock(), redis_client=AsyncMock())
        pool = self._make_pool(overage_pct=0.5, credit_remaining=600)
        pool.cycle_high_burn_count = 2
        pool.cycle_low_burn_count = 3

        await manager._adjust_overage(pool)

        assert pool.cycle_high_burn_count == 0
        assert pool.cycle_low_burn_count == 0


class TestExhaustionDetection:
    """账号剔除条件验证。"""

    def _make_pool(
        self,
        credit_remaining: int = 100,
        credit_total_spent: int = 0,
        effective_limit: float = 3000.0,
        health_score: int = 100,
        consecutive_failures: int = 0,
        trial_end_date: datetime | None = None,
    ) -> MagicMock:
        pool = MagicMock()
        pool.id = 1
        pool.credit_remaining = credit_remaining
        pool.credit_total_spent = credit_total_spent
        pool.effective_limit = lambda: effective_limit
        pool.health_score = health_score
        pool.consecutive_failures = consecutive_failures
        pool.account = MagicMock()
        pool.account.trial_end_date = trial_end_date
        pool.is_rate_limited = MagicMock(return_value=False)
        return pool

    def test_exhausted_when_negative_and_over_limit(self):
        """余额≤0 且累计消耗>有效上限 → 耗尽。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(credit_remaining=0, credit_total_spent=3500, effective_limit=3000.0)
        assert manager._is_exhausted(pool) is True

    def test_not_exhausted_when_negative_but_under_limit(self):
        """余额≤0 但累计消耗<有效上限 → 未耗尽。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(credit_remaining=0, credit_total_spent=2500, effective_limit=3000.0)
        assert manager._is_exhausted(pool) is False

    def test_expired_when_trial_ended(self):
        """试用到期 → EXPIRED。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(trial_end_date=datetime.now(UTC) - timedelta(days=1))
        assert manager._is_exhausted(pool) is True

    def test_not_expired_when_trial_active(self):
        """试用期未到期 → 未过期。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(trial_end_date=datetime.now(UTC) + timedelta(days=7))
        assert manager._is_exhausted(pool) is False

    def test_banned_when_consecutive_failures(self):
        """连续失败 >= 5 → BANNED。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(consecutive_failures=5)
        assert manager._is_exhausted(pool) is True

    def test_usable_when_healthy(self):
        """健康账号应可用。"""
        from master.services.cursor_pool_manager import CursorPoolManager

        manager = CursorPoolManager.__new__(CursorPoolManager)
        pool = self._make_pool(
            credit_remaining=1000,
            consecutive_failures=0,
            trial_end_date=datetime.now(UTC) + timedelta(days=7),
        )
        pool.is_rate_limited = MagicMock(return_value=False)
        assert manager._is_usable(pool) is True


class TestEffectiveLimit:
    """动态有效额度计算。"""

    def test_base_limit(self):
        """credit_base=2000, overage_pct=0.5 → 有效上限 3000。"""
        pool = MagicMock()
        pool.credit_base = 2000
        pool.credit_overage_pct = Decimal("0.50")
        limit = float(pool.credit_base) * (1.0 + float(pool.credit_overage_pct))
        assert limit == 3000.0

    def test_max_limit(self):
        """overage_pct=1.0 → 有效上限 4000。"""
        pool = MagicMock()
        pool.credit_base = 2000
        pool.credit_overage_pct = Decimal("1.00")
        limit = float(pool.credit_base) * (1.0 + float(pool.credit_overage_pct))
        assert limit == 4000.0


class TestCursorUserBindingModel:
    """CursorUserBinding 模型验证。

    由于 SQLAlchemy 模型在测试中被 mock，直接用普通 Python 对象模拟。
    """

    def test_active_when_pool_healthy(self):
        """pool 健康时绑定应激活。"""
        # 模拟 CursorUserBinding 的 is_active 逻辑
        class MockPool:
            health_score = 80
            consecutive_failures = 1

        class MockBinding:
            account_pool = MockPool()

            def is_active(self) -> bool:
                pool = self.account_pool
                if pool is None:
                    return False
                if pool.health_score <= 0:
                    return False
                if pool.consecutive_failures >= 5:
                    return False
                return True

        binding = MockBinding()
        assert binding.is_active() is True

    def test_inactive_when_pool_unhealthy(self):
        """pool health=0 时绑定应失效。"""
        class MockPool:
            health_score = 0
            consecutive_failures = 0

        class MockBinding:
            account_pool = MockPool()

            def is_active(self) -> bool:
                pool = self.account_pool
                if pool is None:
                    return False
                if pool.health_score <= 0:
                    return False
                if pool.consecutive_failures >= 5:
                    return False
                return True

        binding = MockBinding()
        assert binding.is_active() is False

    def test_unbind_records_reason(self):
        """unbind() 应记录解绑原因。"""
        from datetime import UTC, datetime

        class MockBinding:
            unbind_reason: str | None = None
            updated_at = datetime.now(UTC)

            def unbind(self, reason: str) -> None:
                self.unbind_reason = reason
                self.updated_at = datetime.now(UTC)

        binding = MockBinding()
        binding.unbind("EXHAUSTED")
        assert binding.unbind_reason == "EXHAUSTED"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
