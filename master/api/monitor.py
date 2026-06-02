"""队列与调度器状态监控路由.

提供运维人员所需的可观测性接口：
  - GET /api/v1/tasks/queue/stats  — Redis 队列深度与 Worker 进程数
  - GET /api/v1/monitor/schedulers — Token 刷新 / 僵尸清理运行状态

路由前缀: /api/v1
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from master.api.dependencies import ApiKey, DbSession, RedisClient
from master.api.schemas import ApiResponse
from master.core.logging import log
from master.models.enums import CreditCardStatus
from master.services.queue_service import TaskQueueService

router = APIRouter()


# =============================================================================
# Pydantic Response Models
# =============================================================================


class QueueStatsItem(BaseModel):
    """单个队列的统计信息."""

    queue_name: str
    depth: int
    worker_count: int
    oldest_job_age_seconds: int | None


class QueueStatsData(BaseModel):
    """队列统计响应数据."""

    queues: list[QueueStatsItem]
    total_depth: int
    total_workers: int
    health_status: str


class SchedulerItem(BaseModel):
    """单个调度器的状态."""

    name: str
    last_run_at: str | None
    next_run_at: str | None
    this_cycle_success: int
    this_cycle_fail: int
    is_running: bool
    pending_count: int = 0


class SchedulerStatusData(BaseModel):
    """调度器状态响应数据."""

    token_refresh: SchedulerItem
    zombie_cleaner: SchedulerItem


class CardBreakerResetRequest(BaseModel):
    """手动解除信用卡 BIN 熔断请求."""

    bin: str


# =============================================================================
# Queue Stats
# =============================================================================


@router.get(
    "/tasks/queue/stats",
    response_model=ApiResponse,
    summary="任务队列统计",
    description="返回 Redis 任务队列的深度、Worker 进程数和健康状态。",
)
async def get_queue_stats(
    _: ApiKey,
    redis_client: RedisClient,
) -> ApiResponse:
    """获取 Redis 队列统计信息.

    从 Redis 读取队列长度、已入队任务数和 Worker 心跳计数。

    Args:
        _: API Key 认证
        redis_client: Redis 客户端

    Returns:
        ApiResponse: 队列统计
    """
    queue_service = TaskQueueService(redis_client)
    raw_stats = await queue_service.get_queue_stats()

    queue_len = raw_stats.get("queue_length", 0)
    queued_count = raw_stats.get("queued_task_count", 0)

    # Worker 计数：从 Redis 扫描包含 worker 心跳 key 的数量
    worker_keys = await redis_client.keys("worker:heartbeat:*")
    worker_count = len(worker_keys)

    # 队列健康状态判定
    if queue_len == 0:
        health_status = "healthy"
    elif queue_len < 50:
        health_status = "backlog_warning"
    else:
        health_status = "critical"

    # 计算最老任务的等待时间
    oldest_age: int | None = None
    if queued_count > 0:
        task_ids = raw_stats.get("queued_task_ids", [])
        if task_ids:
            created_at = await redis_client.get(f"task:queued_at:{task_ids[0]}")
            if created_at:
                try:
                    created_time = datetime.fromisoformat(created_at)
                    oldest_age = int((datetime.now(UTC) - created_time).total_seconds())
                except Exception:
                    pass

    data = QueueStatsData(
        queues=[
            QueueStatsItem(
                queue_name=raw_stats.get("queue_name", TaskQueueService.QUEUE_NAME),
                depth=queue_len,
                worker_count=worker_count,
                oldest_job_age_seconds=oldest_age,
            )
        ],
        total_depth=queue_len,
        total_workers=worker_count,
        health_status=health_status,
    ).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


# =============================================================================
# Scheduler Status
# =============================================================================

# Redis stats key 前缀（供调度器写入 stats）
SCHEDULER_STATS_KEYS: dict[str, str] = {
    "token_refresh": "scheduler:stats:token_refresh",
    "zombie_cleaner": "scheduler:stats:zombie_cleaner",
}

# 调度间隔（用于估算下次运行时间）
SCHEDULER_INTERVALS: dict[str, str] = {
    "token_refresh": "hourly",
    "zombie_cleaner": "minute",
}


async def _get_scheduler_item(
    redis_client: RedisClient,
    name: str,
    cycle_key: str,
) -> dict[str, Any]:
    """从 Redis 读取单个调度器的状态.

    Args:
        redis_client: Redis 客户端
        name: 调度器显示名称
        cycle_key: 调度器标识 (token_refresh | zombie_cleaner)

    Returns:
        dict: SchedulerItem 结构
    """
    import json

    import redis.asyncio as redis

    stats_key = SCHEDULER_STATS_KEYS.get(cycle_key, f"scheduler:stats:{cycle_key}")
    raw = await redis_client.get(stats_key)

    last_run_at: str | None = None
    this_cycle_success = 0
    this_cycle_fail = 0
    is_running = False
    next_run_at: str | None = None

    if raw:
        try:
            stats = json.loads(raw)
            last_run_at = stats.get("timestamp")
            this_cycle_success = stats.get("refreshed_count", stats.get("reset_count", 0))
            this_cycle_fail = stats.get("ejected_count", stats.get("skipped_count", 0))
        except Exception:
            pass

    # 估算下次运行时间
    interval = SCHEDULER_INTERVALS.get(cycle_key, "hourly")
    if last_run_at and interval:
        try:
            last_time = datetime.fromisoformat(last_run_at)
            if interval == "hourly":
                next_time = last_time + timedelta(hours=1)
            else:
                next_time = last_time + timedelta(minutes=1)
            next_run_at = next_time.isoformat()
        except Exception:
            pass

    return {
        "name": name,
        "last_run_at": last_run_at,
        "next_run_at": next_run_at,
        "this_cycle_success": this_cycle_success,
        "this_cycle_fail": this_cycle_fail,
        "is_running": is_running,
    }


@router.get(
    "/monitor/schedulers",
    response_model=ApiResponse,
    summary="调度器运行状态",
    description="返回 Token 刷新、僵尸清理调度器的运行状态。",
)
async def get_scheduler_status(
    _: ApiKey,
    redis_client: RedisClient,
) -> ApiResponse:
    """获取调度器运行状态.

    从 Redis stats key 读取各调度器的上次运行时间、成功/失败计数，
    并估算下次运行时间。

    Args:
        _: API Key 认证
        redis_client: Redis 客户端

    Returns:
        ApiResponse: 调度器状态
    """
    token_status = await _get_scheduler_item(redis_client, "Token 刷新", "token_refresh")
    zombie_status = await _get_scheduler_item(redis_client, "僵尸清理", "zombie_cleaner")

    # 补充：查询 Cursor 即将过期 Token 数量（从 DB 推断）
    try:
        from sqlalchemy import func, select

        from master.core.database import async_session_maker
        from master.models.cursor_account_pool import CursorAccountPool

        async with async_session_maker() as db:
            expiry_threshold = datetime.now(UTC) + timedelta(hours=4)
            expiring_q = select(func.count(CursorAccountPool.id)).where(
                CursorAccountPool.token_expires_at <= expiry_threshold,
                CursorAccountPool.token_expires_at > datetime.now(UTC),
            )
            expiring_count = (await db.execute(expiring_q)).scalar() or 0
            token_status["pending_count"] = expiring_count
    except Exception as e:
        log.debug(f"[SchedulerStatus] Failed to query expiring tokens: {e}")

    data = SchedulerStatusData(
        token_refresh=SchedulerItem(**token_status),
        zombie_cleaner=SchedulerItem(**zombie_status),
    ).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


# =============================================================================
# Card Circuit Breaker
# =============================================================================


@router.get(
    "/card-breaker/status",
    response_model=ApiResponse,
    summary="Card BIN 熔断状态",
    description="返回当前被封锁的信用卡 BIN 及最近失败记录。",
)
async def get_card_breaker_status(
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """查询信用卡 BIN 熔断状态."""
    from sqlalchemy import func, select

    from master.models.credit_card import CreditCard

    blocked_rows = (
        await db.execute(
            select(
                CreditCard.card_bin,
                func.max(CreditCard.last_fail_at).label("triggered_at"),
                func.max(CreditCard.fail_count).label("fail_count"),
                func.count(CreditCard.id).label("affected_card_count"),
            )
            .where(CreditCard.status == CreditCardStatus.BLOCKED)
            .group_by(CreditCard.card_bin)
            .order_by(func.max(CreditCard.last_fail_at).desc().nullslast())
        )
    ).all()

    recent_cards = (
        await db.execute(
            select(CreditCard)
            .where(CreditCard.fail_count > 0)
            .order_by(CreditCard.last_fail_at.desc().nullslast())
            .limit(20)
        )
    ).scalars().all()

    data = {
        "blocked_bins": [
            {
                "bin": row.card_bin,
                "triggered_at": row.triggered_at,
                "fail_count": row.fail_count or 0,
                "affected_card_count": row.affected_card_count or 0,
            }
            for row in blocked_rows
        ],
        "recent_events": [
            {
                "id": card.id,
                "bin": card.card_bin,
                "card_id": card.id,
                "fail_reason": "card rejected",
                "timestamp": card.last_fail_at,
            }
            for card in recent_cards
        ],
        "total_blocked": len(blocked_rows),
    }
    return ApiResponse(code=0, message="OK", data=data)


@router.post(
    "/card-breaker/reset",
    response_model=ApiResponse,
    summary="重置信用卡 BIN 熔断",
    description="解除指定 BIN 或全部 BIN 的熔断封锁。",
)
async def reset_card_breaker(
    body: CardBreakerResetRequest,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """解除 BIN 熔断。传入 '*' 时重置所有 BLOCKED 卡片."""
    from sqlalchemy import update

    from master.models.credit_card import CreditCard

    card_bin = body.bin.strip()
    if not card_bin:
        return ApiResponse(code=400, message="bin is required")

    stmt = (
        update(CreditCard)
        .where(CreditCard.status == CreditCardStatus.BLOCKED)
        .values(
            status=CreditCardStatus.AVAILABLE,
            fail_count=0,
            last_fail_at=None,
        )
    )
    if card_bin != "*":
        stmt = stmt.where(CreditCard.card_bin == card_bin)

    result = await db.execute(stmt)
    updated_count = result.rowcount or 0

    return ApiResponse(
        code=0,
        message="OK",
        data={"bin": card_bin, "reset_count": updated_count},
    )
