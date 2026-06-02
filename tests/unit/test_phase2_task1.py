"""Phase 2 Task 2.1/2.2/2.3 基础验证测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from master.models.enums import TaskStatus
from master.services.task_status_service import validate_task_status_transition
from master.services.task_watchdog import ORPHAN_TASK_REASON, mark_task_failed, scan_orphan_tasks
from master.services.task_reconciler import reconcile_pending_tasks
from master.core.redis_pool import check_redis_persistence


def test_task_status_machine_includes_running() -> None:
    validate_task_status_transition(TaskStatus.REGISTERING.value, TaskStatus.RUNNING.value)
    validate_task_status_transition(TaskStatus.RUNNING.value, TaskStatus.FAILED.value)


@pytest.mark.asyncio
async def test_mark_task_failed_updates_running_task() -> None:
    task = SimpleNamespace(
        id=1,
        status=TaskStatus.RUNNING.value,
        error_message=None,
        finished_at=None,
    )
    db = MagicMock()
    db.flush = AsyncMock()

    updated = await mark_task_failed(db, task, ORPHAN_TASK_REASON)

    assert updated is True
    assert task.status == TaskStatus.FAILED.value
    assert ORPHAN_TASK_REASON in task.error_message
    assert task.finished_at is not None
    db.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_scan_orphan_tasks_marks_timed_out_running_task_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC)
    task = SimpleNamespace(
        id=100,
        status=TaskStatus.RUNNING.value,
        started_at=now - timedelta(seconds=9999),
        container_id="container-1",
        error_message=None,
        finished_at=None,
    )

    rows = MagicMock()
    rows.scalars.return_value.all.return_value = [task]

    db = MagicMock()
    db.execute = AsyncMock(return_value=rows)
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.close = AsyncMock()

    class DummySessionFactory:
        def __call__(self):
            return db

    monkeypatch.setattr("master.services.task_watchdog.async_session_maker", DummySessionFactory())
    monkeypatch.setattr("master.services.task_watchdog.check_docker_container", AsyncMock(return_value=False))
    monkeypatch.setattr("master.services.task_watchdog.settings", SimpleNamespace(task_timeout=1))

    result = await scan_orphan_tasks({})

    assert result["scanned"] == 1
    assert result["failed"] == 1
    assert task.status == TaskStatus.FAILED.value
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_reconcile_pending_tasks_repairs_missing_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    task = SimpleNamespace(id=200, status=TaskStatus.PENDING.value, created_at=datetime.now(UTC) - timedelta(minutes=10))

    rows = MagicMock()
    rows.scalars.return_value.all.return_value = [task]

    db = MagicMock()
    db.execute = AsyncMock(return_value=rows)
    db.rollback = AsyncMock()
    db.close = AsyncMock()

    redis_client = MagicMock()
    redis_client.exists = AsyncMock(return_value=0)
    redis_client.lrange = AsyncMock(return_value=[])
    redis_client.rpush = AsyncMock()

    class DummySessionFactory:
        def __call__(self):
            return db

    monkeypatch.setattr("master.services.task_reconciler.async_session_maker", DummySessionFactory())
    monkeypatch.setattr("master.services.task_reconciler.pool", SimpleNamespace(get_client=AsyncMock(return_value=redis_client)), raising=False)

    result = await reconcile_pending_tasks({"db": db, "redis_client": redis_client})

    assert result["scanned"] == 1
    assert result["repaired"] == 1
    redis_client.rpush.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_redis_persistence_requires_aof_or_rdb() -> None:
    redis_client = MagicMock()
    redis_client.config_get = AsyncMock(side_effect=[{"appendonly": "no"}, {"save": ""}])

    with pytest.raises(RuntimeError):
        await check_redis_persistence(redis_client)
