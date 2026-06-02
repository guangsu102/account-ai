"""代理池管理 API 路由.

提供代理 CRUD 和健康检测接口。
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import ApiResponse
from master.services.proxy_service import ProxyService

router = APIRouter(prefix="/proxies", tags=["proxies"])


@router.get(
    "",
    response_model=ApiResponse,
    summary="获取代理池统计",
    description="返回代理池的统计信息，包括总数、活跃数、按国家分布等。",
)
async def get_proxy_stats(
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """获取代理池统计信息."""
    service = ProxyService(db)
    stats = await service.get_stats()
    return ApiResponse(code=0, message="OK", data=stats)


@router.post(
    "",
    response_model=ApiResponse,
    summary="添加代理",
    description="添加一个代理到代理池。",
)
async def add_proxy(
    _: ApiKey,
    db: DbSession,
    url: str,
    protocol: str = "socks5",
    country: str | None = None,
    region: str | None = None,
    city: str | None = None,
) -> ApiResponse:
    """添加代理到池中."""
    if not url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL is required",
        )

    service = ProxyService(db)
    proxy = await service.add_proxy(
        url=url,
        protocol=protocol,
        country=country,
        region=region,
        city=city,
    )
    await db.commit()

    return ApiResponse(
        code=0,
        message="OK",
        data={
            "id": proxy.id,
            "url": proxy.url,
            "country": proxy.country,
            "region": proxy.region,
        },
    )


@router.delete(
    "/{proxy_id}",
    response_model=ApiResponse,
    summary="移除代理",
    description="从代理池中移除指定代理。",
)
async def remove_proxy(
    proxy_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """移除代理."""
    service = ProxyService(db)
    success = await service.remove_proxy(proxy_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Proxy {proxy_id} not found",
        )

    await db.commit()
    return ApiResponse(code=0, message="OK", data={"removed": proxy_id})


@router.post(
    "/{proxy_id}/check",
    response_model=ApiResponse,
    summary="检测代理健康",
    description="检测指定代理的健康状态。",
)
async def check_proxy_health(
    proxy_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """检测代理健康状态."""
    service = ProxyService(db)
    is_healthy = await service.check_health(proxy_id)
    await db.commit()

    return ApiResponse(
        code=0,
        message="OK",
        data={
            "proxy_id": proxy_id,
            "is_healthy": is_healthy,
        },
    )


@router.post(
    "/batch-check",
    response_model=ApiResponse,
    summary="批量检测代理健康",
    description="批量检测所有活跃代理的健康状态。",
)
async def batch_check_proxies(
    _: ApiKey,
    db: DbSession,
    limit: int = 100,
) -> ApiResponse:
    """批量检测代理健康状态."""
    service = ProxyService(db)
    stats = await service.batch_check_health(limit=limit)
    return ApiResponse(code=0, message="OK", data=stats)


@router.post(
    "/allocate",
    response_model=ApiResponse,
    summary="分配代理",
    description="按地区分配一个代理 IP。",
)
async def allocate_proxy(
    _: ApiKey,
    db: DbSession,
    country: str | None = None,
    region: str | None = None,
) -> ApiResponse:
    """分配代理."""
    service = ProxyService(db)
    result = await service.allocate_proxy(country=country, region=region)

    if not result.success:
        return ApiResponse(
            code=404,
            message=result.error_message or "No available proxy",
        )

    return ApiResponse(
        code=0,
        message="OK",
        data={
            "proxy_id": result.proxy_id,
            "proxy_url": result.proxy_url,
            "country": result.country,
            "region": result.region,
        },
    )


@router.post(
    "/{proxy_id}/report-success",
    response_model=ApiResponse,
    summary="上报使用成功",
    description="上报代理使用成功，更新成功率统计。",
)
async def report_proxy_success(
    proxy_id: int,
    _: ApiKey,
    db: DbSession,
    response_time_ms: int | None = None,
) -> ApiResponse:
    """上报代理使用成功."""
    service = ProxyService(db)
    await service.report_success(proxy_id, response_time_ms)
    await db.commit()
    return ApiResponse(code=0, message="OK")


@router.post(
    "/{proxy_id}/report-failure",
    response_model=ApiResponse,
    summary="上报使用失败",
    description="上报代理使用失败，更新成功率统计。",
)
async def report_proxy_failure(
    proxy_id: int,
    _: ApiKey,
    db: DbSession,
    reason: str | None = None,
) -> ApiResponse:
    """上报代理使用失败."""
    service = ProxyService(db)
    await service.report_failure(proxy_id, reason)
    await db.commit()
    return ApiResponse(code=0, message="OK")