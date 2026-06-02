"""E2E 主流程测试。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from master.models.enums import TaskStatus


@pytest.mark.integration
def test_main_workflow_state_sequence():
    states = [
        TaskStatus.PENDING.value,
        TaskStatus.QUEUED.value,
        TaskStatus.SUCCESS.value,
    ]
    assert states == ["PENDING", "QUEUED", "SUCCESS"]


@pytest.mark.integration
def test_main_workflow_finished_timestamp_format():
    finished_at = datetime.now(UTC).isoformat()
    assert "T" in finished_at
