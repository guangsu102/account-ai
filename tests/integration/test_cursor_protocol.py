"""Cursor 协议专项测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from master.models.cursor_account_pool import CursorAccountPool


class _FakeAccount:
    def __init__(self, trial_end_date: datetime | None = None) -> None:
        self.trial_end_date = trial_end_date


@pytest.mark.integration
def test_cursor_pool_token_expired_threshold():
    pool = CursorAccountPool.__new__(CursorAccountPool)
    pool.token_expires_at = datetime.now(UTC) + timedelta(hours=3, minutes=59)
    assert pool.is_token_expired() is True


@pytest.mark.integration
def test_cursor_pool_token_not_expired_far_enough():
    pool = CursorAccountPool.__new__(CursorAccountPool)
    pool.token_expires_at = datetime.now(UTC) + timedelta(hours=5)
    assert pool.is_token_expired() is False


@pytest.mark.integration
def test_cursor_pool_trial_days_left_and_repr_fields():
    pool = CursorAccountPool.__new__(CursorAccountPool)
    pool.credit_base = 2000
    pool.credit_overage_pct = 0.5
    pool.credit_remaining = 100
    pool.account = _FakeAccount(trial_end_date=datetime.now(UTC) + timedelta(days=3))

    assert pool.trial_days_left() >= 2
    assert pool.effective_limit() == 3000.0
