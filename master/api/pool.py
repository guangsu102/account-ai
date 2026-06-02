"""Cursor / Windsurf 可用账号路由.

提供前端“可用账号列表”页面所需的列表、统计与刷新接口。
"""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import AccountListResponse, ApiResponse
from master.api.schemas_pool import CursorPoolRefreshResponse
from master.core.docker_scheduler import get_scheduler
from master.core.logging import log
from master.models import Account, CursorAccountPool, PlatformConfig, WindsurfAccountPool
from master.models.enums import AccountStatus, PlatformStatus
from master.models.windsurf_account_pool import TIER_QUOTA_LIMITS
from master.services.cursor_pool_manager import CursorPoolManager
from master.services.windsurf_pool_manager import WindsurfPoolManager

router = APIRouter()


def _offset_from_page(limit: int, offset: int, page: int | None) -> int:
    if page is None:
        return offset
    return max(page - 1, 0) * limit


def _serialize_account(account: Account | None) -> dict | None:
    if account is None:
        return None
    return {
        "id": account.id,
        "platform_id": account.platform_id,
        "email": account.email,
        "account_level": account.account_level,
        "trial_end_date": account.trial_end_date,
        "status": account.status,
        "delivered_at": account.delivered_at,
        "delivered_to": account.delivered_to,
        "created_at": account.created_at,
    }


def _serialize_cursor_pool(pool: CursorAccountPool) -> dict:
    return {
        "id": pool.id,
        "account_id": pool.account_id,
        "machine_id": pool.machine_id,
        "token_imported_at": pool.token_imported_at,
        "token_expires_at": pool.token_expires_at,
        "health_score": pool.health_score,
        "credit_base": pool.credit_base,
        "credit_remaining": pool.credit_remaining,
        "credit_total_spent": pool.credit_total_spent,
        "credit_overage_pct": float(pool.credit_overage_pct),
        "consecutive_failures": pool.consecutive_failures,
        "rate_limit_until": pool.rate_limit_until,
        "last_used_at": pool.last_used_at,
        "last_success_at": pool.last_success_at,
        "created_at": pool.created_at,
        "account": _serialize_account(pool.account),
    }


def _serialize_windsurf_pool(pool: WindsurfAccountPool) -> dict:
    return {
        "id": pool.id,
        "account_id": pool.account_id,
        "tier": pool.tier,
        "health_score": pool.health_score,
        "consecutive_failures": pool.consecutive_failures,
        "daily_tokens_used": pool.daily_tokens_used,
        "weekly_tokens_used": pool.weekly_tokens_used,
        "last_used_at": pool.last_used_at,
        "last_success_at": pool.last_success_at,
        "created_at": pool.created_at,
        "account": _serialize_account(pool.account),
    }


async def _get_platform_id(db, platform_key: str) -> int:
    pid = (
        await db.execute(
            select(PlatformConfig.id).where(
                PlatformConfig.platform_key == platform_key,
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
    ).scalar_one_or_none()
    if not pid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Platform '{platform_key}' not found")
    return pid


async def _list_available_accounts(
    db,
    platform_key: str,
    limit: int,
    offset: int,
    page: int | None = None,
) -> ApiResponse:
    pid = await _get_platform_id(db, platform_key)
    offset = _offset_from_page(limit=limit, offset=offset, page=page)
    total = (await db.execute(select(func.count(Account.id)).where(Account.platform_id == pid, Account.status == AccountStatus.AVAILABLE))).scalar() or 0
    rows = (await db.execute(select(Account).where(Account.platform_id == pid, Account.status == AccountStatus.AVAILABLE).order_by(Account.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    data = AccountListResponse(total=total, accounts=[r for r in rows]).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


@router.get("/pools/cursor", response_model=ApiResponse)
async def list_cursor_pools(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    page: int | None = None,
) -> ApiResponse:
    return await _list_available_accounts(db, "cursor", limit, offset, page)


@router.get("/pools/windsurf", response_model=ApiResponse)
async def list_windsurf_pools(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    page: int | None = None,
) -> ApiResponse:
    return await _list_available_accounts(db, "windsurf", limit, offset, page)


@router.get("/pools/cursor/detail", response_model=ApiResponse)
async def list_cursor_pool_details(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    page: int | None = None,
) -> ApiResponse:
    offset = _offset_from_page(limit=limit, offset=offset, page=page)
    total = (await db.execute(select(func.count(CursorAccountPool.id)))).scalar() or 0
    rows = (
        await db.execute(
            select(CursorAccountPool)
            .order_by(CursorAccountPool.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().unique().all()
    return ApiResponse(
        code=0,
        message="OK",
        data={"total": total, "items": [_serialize_cursor_pool(row) for row in rows]},
    )


@router.get("/pools/windsurf/detail", response_model=ApiResponse)
async def list_windsurf_pool_details(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    page: int | None = None,
) -> ApiResponse:
    offset = _offset_from_page(limit=limit, offset=offset, page=page)
    total = (await db.execute(select(func.count(WindsurfAccountPool.id)))).scalar() or 0
    rows = (
        await db.execute(
            select(WindsurfAccountPool)
            .order_by(WindsurfAccountPool.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().unique().all()
    return ApiResponse(
        code=0,
        message="OK",
        data={"total": total, "items": [_serialize_windsurf_pool(row) for row in rows]},
    )


@router.get("/pools/cursor/stats", response_model=ApiResponse)
async def cursor_stats(_: ApiKey, db: DbSession) -> ApiResponse:
    pid = await _get_platform_id(db, "cursor")
    pools = (
        await db.execute(
            select(CursorAccountPool).join(Account).where(Account.platform_id == pid)
        )
    ).scalars().all()
    total = len(pools)
    healthy = sum(1 for p in pools if p.is_healthy())
    rate_limited = sum(1 for p in pools if p.is_rate_limited())
    exhausted = sum(1 for p in pools if p.credit_remaining <= 0)
    total_credit_remaining = sum(p.credit_remaining for p in pools)
    avg_health = sum(p.health_score for p in pools) / total if total else 0.0
    return ApiResponse(
        code=0,
        message="OK",
        data={
            "total": total,
            "healthy": healthy,
            "rate_limited": rate_limited,
            "exhausted": exhausted,
            "total_credit_remaining": total_credit_remaining,
            "avg_health_score": round(avg_health, 2),
        },
    )


@router.get("/pools/windsurf/stats", response_model=ApiResponse)
async def windsurf_stats(_: ApiKey, db: DbSession) -> ApiResponse:
    pid = await _get_platform_id(db, "windsurf")
    pools = (
        await db.execute(
            select(WindsurfAccountPool).join(Account).where(Account.platform_id == pid)
        )
    ).scalars().all()
    total = len(pools)
    healthy = sum(1 for p in pools if p.is_healthy())
    banned = sum(1 for p in pools if p.health_score <= 0 or p.consecutive_failures >= 5)
    quota_exhausted = sum(1 for p in pools if p.is_quota_exhausted())
    avg_health = sum(p.health_score for p in pools) / total if total else 0.0
    total_daily_used = sum(p.daily_tokens_used for p in pools)
    total_weekly_used = sum(p.weekly_tokens_used for p in pools)
    total_daily_limit = sum(p.daily_quota_limit() for p in pools)
    total_weekly_limit = sum(p.weekly_quota_limit() for p in pools)
    return ApiResponse(code=0, message="OK", data={"total": total, "healthy": healthy, "banned": banned, "quota_exhausted": quota_exhausted, "avg_health_score": round(avg_health, 2), "total_daily_used": total_daily_used, "total_daily_limit": total_daily_limit, "total_weekly_used": total_weekly_used, "total_weekly_limit": total_weekly_limit})


@router.post("/pools/cursor/{pool_id}/refresh", response_model=ApiResponse)
async def refresh_cursor_pool(pool_id: int, _: ApiKey, db: DbSession) -> ApiResponse:
    pool = await db.get(CursorAccountPool, pool_id)
    if not pool:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cursor pool not found")

    account = pool.account
    if not account:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cursor account relation missing")

    log_payload = {
        "pool_id": pool_id,
        "account_id": pool.account_id,
        "email": account.email,
        "machine_id": pool.machine_id,
    }
    log.info(f"[refresh_cursor_pool] start {log_payload}")

    try:
        result = await get_scheduler().refresh_cursor_token(
            account_id=pool.account_id,
            email=account.email,
            password=None,
            machine_id=pool.machine_id,
        )
    except Exception as exc:
        log.exception(f"[refresh_cursor_pool] launcher error: {log_payload}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Failed to refresh cursor token: {exc}") from exc

    if not result:
        log.error(f"[refresh_cursor_pool] no result {log_payload}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to refresh cursor token: empty result")
    if not result.success:
        log.error(f"[refresh_cursor_pool] worker failed {log_payload}, logs={result.logs[-1000:]}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to refresh cursor token: worker reported failure")

    pool.machine_id = result.machine_id
    pool.token_imported_at = result.token_imported_at
    pool.token_expires_at = result.token_expires_at
    if result.access_token and account.local_storage is not None:
        account.local_storage["access_token"] = result.access_token

    await db.flush()
    log.info(
        f"[refresh_cursor_pool] success pool_id={pool_id}, machine_id={pool.machine_id}, "
        f"token_imported_at={pool.token_imported_at.isoformat()}, token_expires_at={pool.token_expires_at.isoformat()}"
    )
    return ApiResponse(
        code=0,
        message="OK",
        data=CursorPoolRefreshResponse(
            pool_id=pool_id,
            machine_id=pool.machine_id,
            token_imported_at=pool.token_imported_at,
            token_expires_at=pool.token_expires_at,
            refreshed=True,
            worker_logs=result.logs[-1000:],
        ).model_dump(),
    )
