"""平台池配置 CRUD 路由.

Phase 7 Task 1 + Phase 9: 平台池配置管理 + 自动账号池补充

提供平台运行时的池管理参数（min/max_size、批次量、间隔等）查询与更新，
以及手动触发补号、统计查询、补号历史接口。

路由前缀: /api/v1/pool-config
"""

from fastapi import APIRouter, HTTPException, status

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import (
    ApiResponse,
    PoolConfigItemResponse,
    PoolConfigListResponse,
    PoolConfigUpdateRequest,
    PoolReplenishHistoryItem,
    PoolReplenishHistoryResponse,
    PoolStatsResponse,
)
from master.core.logging import log
from master.models import PlatformConfig, PlatformStatus

router = APIRouter(prefix="/pool-config")


# ==========================================
# GET /api/v1/pool-config — 查询所有平台池配置
# ==========================================

@router.get(
    "",
    response_model=ApiResponse,
    summary="查询所有平台池配置",
    description="返回所有平台（含已禁用的）的运行时池管理配置参数。",
)
async def list_pool_configs(
    _: ApiKey,
    db: DbSession,
    enabled_only: bool = True,
) -> ApiResponse:
    """查询所有平台池配置."""
    from sqlalchemy import func, select

    query = select(PlatformConfig)
    if enabled_only:
        query = query.where(PlatformConfig.status == PlatformStatus.ENABLED)
    query = query.order_by(PlatformConfig.id)

    count_q = select(func.count(PlatformConfig.id))
    if enabled_only:
        count_q = count_q.where(PlatformConfig.status == PlatformStatus.ENABLED)
    total = (await db.execute(count_q)).scalar() or 0

    rows = (await db.execute(query)).scalars().all()

    configs = [
        PoolConfigItemResponse(
            platform_id=r.id,
            platform_key=r.platform_key,
            name=r.name,
            status=r.status,
            pool_min_size=r.pool_min_size,
            pool_max_size=r.pool_max_size,
            pool_batch_size=r.pool_batch_size,
            pool_interval_seconds=r.pool_interval_seconds,
            pool_enabled=r.pool_enabled,
            last_replenishment_at=r.last_replenishment_at,
            replenish_success_count=getattr(r, "replenish_success_count", 0),
            replenish_fail_count=getattr(r, "replenish_fail_count", 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]

    data = PoolConfigListResponse(total=total, pool_configs=configs).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# GET /api/v1/pool-config/{platform_id} — 查询单个平台池配置
# ==========================================

@router.get(
    "/{platform_id:int}",
    response_model=ApiResponse,
    summary="查询单个平台池配置",
    description="通过平台 ID 查询该平台的完整池管理配置。",
)
async def get_pool_config(
    platform_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """查询单个平台池配置."""
    from sqlalchemy import select

    row = (
        await db.execute(
            select(PlatformConfig).where(PlatformConfig.id == platform_id)
        )
    ).scalar_one_or_none()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Platform config {platform_id} not found",
        )

    data = PoolConfigItemResponse(
        platform_id=row.id,
        platform_key=row.platform_key,
        name=row.name,
        status=row.status,
        pool_min_size=row.pool_min_size,
        pool_max_size=row.pool_max_size,
        pool_batch_size=row.pool_batch_size,
        pool_interval_seconds=row.pool_interval_seconds,
        pool_enabled=row.pool_enabled,
        last_replenishment_at=row.last_replenishment_at,
        replenish_success_count=getattr(row, "replenish_success_count", 0),
        replenish_fail_count=getattr(row, "replenish_fail_count", 0),
        created_at=row.created_at,
        updated_at=row.updated_at,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# PUT /api/v1/pool-config/{platform_id} — 更新平台池配置
# ==========================================

@router.put(
    "/{platform_id:int}",
    response_model=ApiResponse,
    summary="更新平台池配置",
    description="更新指定平台的运行时池管理参数，支持部分更新（只传需要改的字段）。",
)
async def update_pool_config(
    platform_id: int,
    request: PoolConfigUpdateRequest,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """更新平台池配置."""
    from sqlalchemy import select

    row = (
        await db.execute(
            select(PlatformConfig).where(PlatformConfig.id == platform_id)
        )
    ).scalar_one_or_none()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Platform config {platform_id} not found",
        )

    if request.pool_min_size is not None:
        row.pool_min_size = request.pool_min_size
    if request.pool_max_size is not None:
        row.pool_max_size = request.pool_max_size
    if request.pool_batch_size is not None:
        row.pool_batch_size = request.pool_batch_size
    if request.pool_interval_seconds is not None:
        row.pool_interval_seconds = request.pool_interval_seconds
    if request.pool_enabled is not None:
        row.pool_enabled = request.pool_enabled

    log.info(
        f"Pool config updated: platform_id={platform_id}, "
        f"pool_min={row.pool_min_size}, pool_max={row.pool_max_size}, "
        f"batch={row.pool_batch_size}, interval={row.pool_interval_seconds}s, "
        f"enabled={row.pool_enabled}"
    )

    data = PoolConfigItemResponse(
        platform_id=row.id,
        platform_key=row.platform_key,
        name=row.name,
        status=row.status,
        pool_min_size=row.pool_min_size,
        pool_max_size=row.pool_max_size,
        pool_batch_size=row.pool_batch_size,
        pool_interval_seconds=row.pool_interval_seconds,
        pool_enabled=row.pool_enabled,
        last_replenishment_at=row.last_replenishment_at,
        replenish_success_count=getattr(row, "replenish_success_count", 0),
        replenish_fail_count=getattr(row, "replenish_fail_count", 0),
        created_at=row.created_at,
        updated_at=row.updated_at,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# POST /api/v1/pool-config/{platform_id}/trigger — 手动触发补号
# ==========================================

@router.post(
    "/{platform_id:int}/trigger",
    response_model=ApiResponse,
    summary="手动触发补号",
    description="绕过 min_size 检查，立即触发一次补号任务（常用于紧急补号场景）。",
)
async def trigger_pool_replenishment(
    platform_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """手动触发平台池补号.

    绕过 min_size 和冷却期检查，强制触发补号任务。
    仍受 pool_max_size 上限约束。
    """
    from master.services.pool_replenishment_service import PoolReplenishmentService

    svc = PoolReplenishmentService(db)

    try:
        result = await svc.force_trigger(platform_id)
        await db.commit()
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    return ApiResponse(
        code=0,
        message="OK",
        data={
            "platform_id": result.platform_id,
            "platform_key": result.platform_key,
            "dispatched": result.dispatched,
            "reason": result.reason,
            "note": result.note,
        },
    )


# ==========================================
# GET /api/v1/pool-config/{platform_id}/replenish/history — 补号历史
# ==========================================

@router.get(
    "/{platform_id:int}/replenish/history",
    response_model=ApiResponse,
    summary="补号历史记录",
    description="查询自动补号任务的执行历史（仅 source='auto_replenish'），支持分页。",
)
async def get_replenish_history(
    platform_id: int,
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
) -> ApiResponse:
    """查询补号历史记录."""
    from sqlalchemy import select

    from master.services.pool_replenishment_service import PoolReplenishmentService

    # 验证平台存在
    row = (
        await db.execute(
            select(PlatformConfig).where(PlatformConfig.id == platform_id)
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Platform config {platform_id} not found",
        )

    svc = PoolReplenishmentService(db)
    items, total = await svc.get_replenish_history(
        platform_id=platform_id,
        limit=limit,
        offset=offset,
    )

    history_items = [
        PoolReplenishHistoryItem(
            task_id=item.task_id,
            status=item.status,
            source=item.source,
            created_at=item.created_at,
            finished_at=item.finished_at,
            email_asset_id=item.email_asset_id,
            account_id=item.account_id,
            error_message=item.error_message,
        )
        for item in items
    ]

    data = PoolReplenishHistoryResponse(
        total=total,
        items=history_items,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# GET /api/v1/pool-config/{platform_id}/stats — 平台池统计
# ==========================================

@router.get(
    "/{platform_id:int}/stats",
    response_model=ApiResponse,
    summary="平台池统计",
    description="返回当前池大小、健康度、是否需要补号等运行时统计信息。",
)
async def get_pool_stats(
    platform_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """获取平台池统计信息.

    统计维度：
    - 当前 AVAILABLE 账号数（池大小，JOIN 池表过滤 health_score > 0）
    - 健康账号占比（health_score >= 80）
    - 是否低于 min_size（需要补号）
    - 补号统计（成功/失败次数，Phase 9 新增）
    """
    from sqlalchemy import select

    from master.models import Account
    from master.services.pool_size_service import PoolSizeService

    config_row = await db.get(PlatformConfig, platform_id)
    if not config_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Platform config {platform_id} not found",
        )

    # 使用 PoolSizeService 获取统一统计（Cursor + Windsurf 均支持）
    pool_service = PoolSizeService(db)
    stats = await pool_service.get_pool_stats(
        platform_key=config_row.platform_key,
        pool_min_size=config_row.pool_min_size,
    )

    data = PoolStatsResponse(
        platform_id=config_row.id,
        platform_key=config_row.platform_key,
        pool_size=stats.available_count,
        pool_min_size=config_row.pool_min_size,
        pool_max_size=config_row.pool_max_size,
        pool_enabled=config_row.pool_enabled,
        need_replenishment=stats.need_replenishment,
        total_accounts=stats.total_count,
        healthy_ratio=stats.healthy_ratio,
        last_replenishment_at=config_row.last_replenishment_at,
        replenish_success_count=getattr(config_row, "replenish_success_count", 0),
        replenish_fail_count=getattr(config_row, "replenish_fail_count", 0),
        created_at=config_row.created_at,
    ).model_dump()

    return ApiResponse(code=0, message="OK", data=data)
