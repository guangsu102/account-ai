"""Platform 平台配置路由.

提供平台查询与更新接口，供下游系统了解系统支持哪些平台。
"""

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import (
    ApiResponse,
    PlatformItemResponse,
    PlatformListResponse,
)
from master.core.logging import log
from master.models import PlatformConfig, PlatformStatus

router = APIRouter()


@router.get(
    "/platforms",
    response_model=ApiResponse,
    summary="查询可用平台列表",
    description="返回所有状态为 ENABLED 的平台配置列表。",
)
async def list_platforms(
    _: ApiKey,
    db: DbSession,
    enabled_only: bool = Query(
        default=True,
        description="仅返回启用的平台",
    ),
) -> ApiResponse:
    """查询平台列表.

    Args:
        _: API Key 认证
        db: 数据库会话
        enabled_only: 是否仅返回启用的平台

    Returns:
        ApiResponse: 平台配置列表
    """
    from sqlalchemy import func, select

    query = select(PlatformConfig)
    if enabled_only:
        query = query.where(PlatformConfig.status == PlatformStatus.ENABLED)

    count_q = select(func.count(PlatformConfig.id))
    if enabled_only:
        count_q = count_q.where(PlatformConfig.status == PlatformStatus.ENABLED)
    total = (await db.execute(count_q)).scalar() or 0

    rows = (await db.execute(query.order_by(PlatformConfig.id))).scalars().all()

    platforms = [PlatformItemResponse.model_validate(r) for r in rows]
    data = PlatformListResponse(total=total, platforms=platforms).model_dump()

    return ApiResponse(code=0, message="OK", data=data)


@router.get(
    "/platforms/{platform_key}",
    response_model=ApiResponse,
    summary="查询单个平台配置",
    description="通过平台标识 (如 cursor) 查询详细信息。",
)
async def get_platform(
    platform_key: str,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """查询单个平台配置.

    Args:
        platform_key: 平台唯一标识
        _: API Key 认证
        db: 数据库会话

    Returns:
        ApiResponse: 平台配置详情
    """
    from sqlalchemy import select

    query = select(PlatformConfig).where(PlatformConfig.platform_key == platform_key)
    row = (await db.execute(query)).scalar_one_or_none()

    if not row:
        return ApiResponse(code=404, message=f"Platform '{platform_key}' not found")

    data = PlatformItemResponse.model_validate(row).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


# ==========================================
# PATCH /api/v1/platforms/{platform_key} — 更新平台配置
# ==========================================

class PlatformUpdateRequest(BaseModel):
    """PATCH /api/v1/platforms/{platform_key} 请求体."""

    status: str | None = Field(default=None, description="平台状态: ENABLED / DISABLED")
    promo_code: str | None = Field(default=None, description="优惠码")

    model_config = {"extra": "forbid"}


@router.patch(
    "/platforms/{platform_key}",
    response_model=ApiResponse,
    summary="更新平台配置",
    description="更新指定平台的基础配置参数（状态 / 优惠码）。",
)
async def update_platform(
    platform_key: str,
    request: PlatformUpdateRequest,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """更新平台配置.

    Args:
        platform_key: 平台唯一标识
        request: 更新请求体
        _: API Key 认证
        db: 数据库会话

    Returns:
        ApiResponse: 更新后的平台配置
    """
    from sqlalchemy import select

    query = select(PlatformConfig).where(PlatformConfig.platform_key == platform_key)
    row = (await db.execute(query)).scalar_one_or_none()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Platform '{platform_key}' not found",
        )

    if request.status is not None:
        valid_statuses = {PlatformStatus.ENABLED.value, PlatformStatus.DISABLED.value}
        if request.status not in valid_statuses:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status. Must be one of {valid_statuses}",
            )
        row.status = PlatformStatus(request.status)
        log.info(f"Platform '{platform_key}' status changed to {row.status}")

    if request.promo_code is not None:
        row.promo_code = request.promo_code if request.promo_code != "" else None
        log.info(f"Platform '{platform_key}' promo_code updated")

    await db.flush()

    data = PlatformItemResponse.model_validate(row).model_dump()
    return ApiResponse(code=0, message="OK", data=data)
