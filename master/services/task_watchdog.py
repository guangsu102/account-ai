"""孤儿任务扫描与收敛服务。

阶段二 Task 2.1：定时扫描 `RUNNING` 状态且已超时的任务，
在确认对应 Worker 容器已不存在后，将任务强制标记为 `FAILED`。

该模块尽量保持最小侵入：
- 仅处理明显超时且容器已退出的任务，降低误杀概率
- 状态变更幂等，重复扫描不会重复修改同一任务
- 失败原因使用固定枚举值，方便统计与告警

Phase 11 增强：自动重试机制
- 孤儿任务检测时判断 retry_count < MAX_AUTO_RETRY
- 符合条件的任务自动重新入队
- 超过重试上限才标记为 CRASHED
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger as log
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.core.database import async_session_maker
from master.models.enums import TaskStatus
from master.models.task_log import TaskLog
from master.services.task_status_service import normalize_task_status

ORPHAN_TASK_REASON = "ZOMBIE_TIMEOUT"
ORPHAN_TASK_GRACE_SECONDS = 60
SCAN_INTERVAL_SECONDS = 300

# 自动重试配置
MAX_AUTO_RETRY = 3  # 最大自动重试次数
RETRY_DELAY_SECONDS = 300  # 重试延迟（秒）


@dataclass(slots=True)
class OrphanTaskScanResult:
    scanned: int = 0
    failed: int = 0
    skipped_alive: int = 0
    skipped_non_running: int = 0
    auto_retried: int = 0  # 新增：自动重试计数
    retry_exhausted: int = 0  # 新增：重试耗尽计数


async def check_docker_container(container_id: str | None) -> bool:
    """检查容器是否仍然存活。

    默认实现仅在可用时访问 Docker；若 Docker 不可用或查询失败，
    返回 False，使扫描逻辑可以继续推进。
    """
    if not container_id:
        return False

    try:
        import docker
    except Exception:
        return False

    try:
        client = docker.from_env()
        container = client.containers.get(container_id)
        status = getattr(container, "status", None)
        return status not in {"exited", "dead", "removing"}
    except Exception:
        return False


async def mark_task_failed(db: AsyncSession, task: TaskLog, reason: str) -> bool:
    """将任务标记为失败。返回是否发生了状态更新。"""
    current_status = normalize_task_status(task.status)
    if current_status != TaskStatus.RUNNING.value:
        return False

    task.status = TaskStatus.FAILED.value
    task.error_message = reason if not task.error_message else f"{task.error_message}\n[{reason}]"
    task.finished_at = datetime.now(UTC)
    await db.flush()
    return True


async def auto_retry_task(
    db: AsyncSession,
    task: TaskLog,
    redis_client: Any,
) -> bool:
    """自动重试任务。

    Args:
        db: 数据库会话
        task: 任务记录
        redis_client: Redis 客户端

    Returns:
        True 重试成功，False 重试失败或超过上限
    """
    from master.models.email_asset import EmailAsset
    from master.models.enums import EmailAssetStatus
    from master.models.platform_config import PlatformConfig
    from master.services.queue_service import TaskQueueService, TaskQueueError, TaskAlreadyQueuedError
    from master.core.config import settings

    retry_count = task.retry_count or 0

    # 检查是否超过重试上限
    if retry_count >= MAX_AUTO_RETRY:
        log.warning(
            f"[task_watchdog] task_id={task.id} 超过最大重试次数 {MAX_AUTO_RETRY}，"
            f"将标记为 CRASHED"
        )
        return False

    # 获取邮箱资产
    email_asset = None
    if task.email_asset_id:
        email_asset = await db.get(EmailAsset, task.email_asset_id)
        if email_asset and email_asset.status != EmailAssetStatus.AVAILABLE:
            # 重新分配邮箱
            email_asset.status = EmailAssetStatus.ASSIGNED
            email_asset.assigned_at = datetime.now(UTC)

    # 获取平台配置
    platform = await db.get(PlatformConfig, task.platform_id)
    if not platform:
        log.warning(f"[task_watchdog] task_id={task.id} 平台配置不存在，无法重试")
        return False

    if not email_asset:
        log.warning(f"[task_watchdog] task_id={task.id} 无可用邮箱资产，无法重试")
        return False

    # 重新入队
    try:
        queue_service = TaskQueueService(redis_client)
        fernet = settings.encryption.fernet
        email_password = email_asset.decrypt_password(fernet)

        await queue_service.enqueue_register_task_or_raise(
            task_id=task.id,
            platform=platform.platform_key,
            email=email_asset.email,
            email_password=email_password,
            proxy_url=email_asset.proxy_url or "",
            mail_sender=getattr(platform, "mail_sender", "") or "",
            mail_keyword=getattr(platform, "mail_keyword", "") or "",
            promo_code=getattr(platform, "promo_code", "") or "",
            upgrade_strategy=getattr(platform, "upgrade_strategy", "NONE") or "NONE",
            email_asset_id=email_asset.id,
            replenish=getattr(task, "source", "") == "auto_replenish",
        )
    except TaskAlreadyQueuedError:
        log.warning(f"[task_watchdog] task_id={task.id} 已在队列中，跳过重试")
        return True  # 已在队列中，算作成功
    except TaskQueueError as e:
        log.error(f"[task_watchdog] task_id={task.id} 入队失败: {e}")
        return False
    except Exception as e:
        log.error(f"[task_watchdog] task_id={task.id} 重试异常: {e}")
        return False

    # 更新任务状态
    task.retry_count = retry_count + 1
    task.status = TaskStatus.QUEUED.value
    task.error_message = None
    task.screenshot_base64 = None
    task.step_detail = f"Auto retry #{task.retry_count}"
    task.sub_status = None
    task.started_at = None
    task.finished_at = None
    task.updated_at = datetime.now(UTC)

    await db.flush()

    log.info(
        f"[task_watchdog] task_id={task.id} 自动重试成功 "
        f"(retry_count={task.retry_count}/{MAX_AUTO_RETRY})"
    )
    return True


async def scan_orphan_tasks(
    ctx: dict[str, Any] | None = None,
    redis_client: Any = None,
) -> dict[str, int]:
    """扫描超时孤儿任务并强制收敛。

    增强版：支持自动重试机制
    - retry_count < MAX_AUTO_RETRY 的任务自动重新入队
    - 超过重试上限的任务标记为 CRASHED

    Args:
        ctx: arq 上下文，可包含 `db` 或 `redis` 等依赖。
        redis_client: Redis 客户端（可选，用于重试入队）

    Returns:
        dict: 扫描统计结果。
    """
    timeout_threshold = datetime.now(UTC) - timedelta(
        seconds=settings.task_timeout + ORPHAN_TASK_GRACE_SECONDS
    )

    db: AsyncSession | None = None
    created_session = False
    created_redis = False

    if ctx and isinstance(ctx.get("db"), AsyncSession):
        db = ctx["db"]
    else:
        db = async_session_maker()
        created_session = True

    # 获取 Redis 客户端
    if redis_client is None:
        if ctx and ctx.get("redis"):
            redis_client = ctx["redis"]
        else:
            import redis.asyncio as aioredis
            redis_client = aioredis.from_url(settings.redis.url, decode_responses=True)
            created_redis = True

    result = OrphanTaskScanResult()
    try:
        query = (
            select(TaskLog)
            .where(TaskLog.started_at.is_not(None))
            .where(TaskLog.started_at < timeout_threshold)
            .where(TaskLog.status == TaskStatus.RUNNING.value)
        )
        rows = await db.execute(query)
        tasks = list(rows.scalars().all())
        result.scanned = len(tasks)

        for task in tasks:
            if normalize_task_status(task.status) != TaskStatus.RUNNING.value:
                result.skipped_non_running += 1
                continue

            container_alive = await check_docker_container(task.container_id)
            if container_alive:
                result.skipped_alive += 1
                continue

            # 尝试自动重试
            retry_success = await auto_retry_task(db, task, redis_client)

            if retry_success:
                result.auto_retried += 1
            else:
                # 重试失败或超过上限，标记为 CRASHED
                task.status = TaskStatus.CRASHED.value
                task.error_message = (
                    f"{ORPHAN_TASK_REASON} (retry exhausted: {task.retry_count or 0}/{MAX_AUTO_RETRY})"
                    if not task.error_message
                    else f"{task.error_message}\n[{ORPHAN_TASK_REASON}]"
                )
                task.finished_at = datetime.now(UTC)
                result.retry_exhausted += 1
                log.warning(
                    f"[task_watchdog] task_id={task.id} 标记为 CRASHED "
                    f"(retry_count={task.retry_count or 0})"
                )

        if result.auto_retried > 0 or result.retry_exhausted > 0:
            await db.commit()

        return result.__dict__
    except Exception:
        if db is not None:
            await db.rollback()
        raise
    finally:
        if created_session and db is not None:
            await db.close()
        if created_redis and redis_client is not None:
            await redis_client.close()
