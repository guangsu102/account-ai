"""Task 状态流转与脏值兼容测试。"""

from __future__ import annotations

import pytest

from master.services.task_status_service import normalize_task_status, validate_task_status_transition


def test_normalize_task_status_maps_queued_to_pending() -> None:
    assert normalize_task_status("QUEUED") == "PENDING"


def test_validate_task_status_transition_accepts_queued_as_persistent_dirty_value() -> None:
    # 旧脏值不应让状态机直接炸掉
    validate_task_status_transition("QUEUED", "INIT")


@pytest.mark.parametrize(
    ("current_status", "next_status"),
    [
        ("QUEUED", "REGISTERING"),
        ("QUEUED", "FAILED"),
    ],
)
def test_validate_task_status_transition_handles_queued_current_state(
    current_status: str,
    next_status: str,
) -> None:
    validate_task_status_transition(current_status, next_status)
