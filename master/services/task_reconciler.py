"""任务入队一致性对账服务.

阶段二 Task 2.2：补偿 DB 已创建但 Redis 队列未入队的幽灵任务。
优先采用最小侵入方式，通过周期扫描 PENDING 任务并在 Redis 中查找幂等键或队列痕迹，
必要时重新入队，避免任务静默丢失。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger as log
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.database import async_session_maker
from master.models.enums import TaskStatus
from master.models.task_log import TaskLog
from master.services.queue_service import TaskQueueService
from master.services.task_status_service import normalize_task_status

RECONCILE_GRACE_SECONDS = 120
RECONCILE_SCAN_INTERVAL_SECONDS = 60


@dataclass(slots=True)
class TaskReconcileResult:
    scanned: int = 0
    repaired: int = 0
    skipped_queued: int = 0
    skipped_recent: int = 0


async def _task_already_in_queue(redis_client: Any, task_id: int) -> bool:
    queue_service = TaskQueueService(redis_client)
    queue_key = f"task:queued:{task_id}"
    exists = await redis_client.exists(queue_key)
    if exists:
        return True
    queued_jobs = await redis_client.lrange(queue_service.QUEUE_NAME, 0, -1)
    needle = f'"task_id": {task_id}'.encode()
    return any(needle in job for job in queued_jobs)


async def reconcile_pending_tasks(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """扫描并补偿疑似丢失的待执行任务。"""
    db: AsyncSession | None = None
    created_session = False
    redis_client: Any | None = None

    if ctx:
        if isinstance(ctx.get("db"), AsyncSession):
            db = ctx["db"]
        redis_client = ctx.get("redis") or ctx.get("redis_client")

    if db is None:
        db = async_session_maker()
        created_session = True
    if redis_client is None:
        from master.core.redis_pool import pool

        redis_client = await pool.get_client()

    result = TaskReconcileResult()
    try:
        threshold = datetime.now(UTC) - timedelta(seconds=RECONCILE_GRACE_SECONDS)
        query = (
            select(TaskLog)
            .where(TaskLog.status == TaskStatus.PENDING.value)
            .where(TaskLog.created_at < threshold)
        )
        rows = await db.execute(query)
        tasks = list(rows.scalars().all())
        result.scanned = len(tasks)

        for task in tasks:
            if normalize_task_status(task.status) != TaskStatus.PENDING.value:
                continue
            if await _task_already_in_queue(redis_client, task.id):
                result.skipped_queued += 1
                continue

            log.warning(f"[task_reconciler] repairing missing queue entry: task_id={task.id}")
            await redis_client.rpush(
                TaskQueueService.QUEUE_NAME,
                f'{{"task_id": {task.id}, "task_type": "{TaskType.REGISTER.value}"}}',
            )
            result.repaired += 1

        return result.__dict__
    except Exception:
        if db is not None:
            await db.rollback()
        raise
    finally:
        if created_session and db is not None:
            await db.close()
