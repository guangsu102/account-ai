"""管理员监控路由.

V2 架构下，客户 API Key、配额和调用用量由 New-API 负责。
本模块仅保留账号池自身的运营监控接口。
"""

from fastapi import APIRouter, Query

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import ApiResponse

router = APIRouter(prefix="/admin")


# =============================================================================
# Pool Health Trend (Dashboard 趋势图)
# =============================================================================


@router.get(
    "/pool-health-trend",
    response_model=ApiResponse,
    summary="账号池健康分趋势",
    description="查询近 N 天账号池平均健康分趋势，供 Dashboard 趋势图展示真实数据。",
)
async def get_pool_health_trend(
    _: ApiKey,
    db: DbSession,
    days: int = Query(
        default=14,
        ge=1,
        le=90,
        description="查询天数（默认 14 天）",
    ),
) -> ApiResponse:
    """返回近 N 天账号池健康分快照数据。

    Args:
        _: API Key 认证
        db: 数据库会话
        days: 查询天数

    Returns:
        ApiResponse: cursor 和 windsurf 双平台近 N 天健康分趋势数组
    """
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func, select

    from master.models.pool_health_snapshot import PoolHealthSnapshot

    bj_tz = timezone(timedelta(hours=8))
    cutoff = datetime.now(bj_tz) - timedelta(days=days)

    trend_q = (
        select(
            PoolHealthSnapshot.platform_key,
            PoolHealthSnapshot.snapshot_date,
            func.avg(PoolHealthSnapshot.avg_health_score).label("avg_score"),
            func.max(PoolHealthSnapshot.account_count).label("account_count"),
            func.max(PoolHealthSnapshot.healthy_count).label("healthy_count"),
        )
        .where(PoolHealthSnapshot.snapshot_date >= cutoff)
        .group_by(
            PoolHealthSnapshot.platform_key,
            PoolHealthSnapshot.snapshot_date,
        )
        .order_by(PoolHealthSnapshot.platform_key, PoolHealthSnapshot.snapshot_date)
    )

    rows = (await db.execute(trend_q)).all()

    # 按平台分组
    cursor_trend: list[dict] = []
    windsurf_trend: list[dict] = []
    for row in rows:
        entry = {
            "date": row.snapshot_date.strftime("%m/%d"),
            "avg_score": round(float(row.avg_score or 0), 1),
            "account_count": row.account_count or 0,
            "healthy_count": row.healthy_count or 0,
        }
        if row.platform_key == "cursor":
            cursor_trend.append(entry)
        else:
            windsurf_trend.append(entry)

    data = {
        "cursor": cursor_trend,
        "windsurf": windsurf_trend,
        "days": days,
    }
    return ApiResponse(code=0, message="OK", data=data)
