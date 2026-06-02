"""账号池负载均衡测试。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from master.services.cursor_select_strategy import is_usable, score_account


@dataclass
class _FakeAccount:
    trial_end_date: datetime | None = None


class _FakePool:
    def __init__(
        self,
        *,
        credit_remaining: int = 100,
        effective_limit_value: float = 200.0,
        health_score: int = 100,
        consecutive_failures: int = 0,
        rate_limit_until: datetime | None = None,
        trial_end_date: datetime | None = None,
    ) -> None:
        self.credit_remaining = credit_remaining
        self._effective_limit_value = effective_limit_value
        self.health_score = health_score
        self.consecutive_failures = consecutive_failures
        self.rate_limit_until = rate_limit_until
        self.account = _FakeAccount(trial_end_date=trial_end_date)

    def effective_limit(self) -> float:
        return self._effective_limit_value

    def is_rate_limited(self) -> bool:
        return self.rate_limit_until is not None and datetime.now(UTC) < self.rate_limit_until


@pytest.mark.integration
def test_score_account_prefers_affinity():
    base = _FakePool(credit_remaining=50, health_score=80)
    affinity = _FakePool(credit_remaining=50, health_score=80)

    assert score_account(affinity, True) > score_account(base, False)


@pytest.mark.integration
def test_is_usable_filters_rate_limited_and_failed_accounts():
    rate_limited = _FakePool(rate_limit_until=datetime.now(UTC) + timedelta(minutes=5))
    failed = _FakePool(consecutive_failures=5)
    healthy = _FakePool()

    assert is_usable(rate_limited) is False
    assert is_usable(failed) is False
    assert is_usable(healthy) is True


@pytest.mark.integration
def test_score_account_penalizes_failure_and_low_credit():
    good = _FakePool(credit_remaining=150, health_score=100, consecutive_failures=0)
    bad = _FakePool(credit_remaining=0, health_score=30, consecutive_failures=3)

    assert score_account(good, False) > score_account(bad, False)
