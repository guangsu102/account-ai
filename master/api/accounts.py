"""Account 成品账号路由.

提供账号查询、提卡等接口 (多平台版)。
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import (
    AccountDeliverRequest,
    AccountItemResponse,
    AccountListResponse,
    ApiResponse,
)
from master.models import Account, PlatformConfig
from master.models.enums import AccountStatus, PlatformStatus

router = APIRouter()


async def _resolve_platform_id(db: DbSession, platform: str | None) -> int | None:
    """Resolve an enabled platform key to its database id."""
    if not platform:
        return None

    from sqlalchemy import select

    platform_id = (
        await db.execute(
            select(PlatformConfig.id).where(
                PlatformConfig.platform_key == platform,
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
    ).scalar_one_or_none()
    if not platform_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Platform '{platform}' not found",
        )
    return platform_id


def _parse_account_status(status_value: str | None) -> AccountStatus | None:
    if not status_value:
        return None
    try:
        return AccountStatus(status_value)
    except ValueError as exc:
        valid = ", ".join(item.value for item in AccountStatus)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid account status '{status_value}'. Must be one of: {valid}",
        ) from exc


async def _list_accounts(
    db: DbSession,
    limit: int,
    offset: int,
    platform: str | None,
    status_value: str | None,
) -> ApiResponse:
    """Shared account list query used by the general and available-only routes."""
    from sqlalchemy import func, select

    platform_id = await _resolve_platform_id(db, platform)
    account_status = _parse_account_status(status_value)

    filters = []
    if platform_id:
        filters.append(Account.platform_id == platform_id)
    if account_status:
        filters.append(Account.status == account_status)

    count_q = select(func.count(Account.id))
    query = select(Account)
    for condition in filters:
        count_q = count_q.where(condition)
        query = query.where(condition)

    total = (await db.execute(count_q)).scalar() or 0
    rows = (
        await db.execute(
            query.order_by(Account.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()

    accounts = [AccountItemResponse.model_validate(r) for r in rows]
    data = AccountListResponse(total=total, accounts=accounts).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


@router.get(
    "/accounts",
    response_model=ApiResponse,
    summary="查询账号列表",
    description="返回成品账号列表，支持按平台和账号状态过滤。",
)
async def list_accounts(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    platform: str | None = None,
    status: str | None = None,
) -> ApiResponse:
    """查询成品账号列表."""
    return await _list_accounts(
        db=db,
        limit=limit,
        offset=offset,
        platform=platform,
        status_value=status,
    )


@router.get(
    "/accounts/available",
    response_model=ApiResponse,
    summary="查询可用账号",
    description="返回所有状态为 AVAILABLE 的成品账号列表，支持按平台标识过滤。",
)
async def list_available_accounts(
    _: ApiKey,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
    platform: str | None = None,
    status: str | None = None,
) -> ApiResponse:
    """查询可用账号列表.

    Args:
        _: API Key 认证
        db: 数据库会话
        limit: 每页数量，默认 20
        offset: 偏移量，默认 0
        platform: 按平台标识过滤 (如 cursor)
        status: 按账号状态过滤 (如 AVAILABLE / DELIVERED / BANNED / EXPIRED)

    Returns:
        ApiResponse: 可用账号列表
    """
    return await _list_accounts(
        db=db,
        limit=limit,
        offset=offset,
        platform=platform,
        status_value=status or AccountStatus.AVAILABLE.value,
    )


@router.post(
    "/accounts/deliver",
    response_model=ApiResponse,
    status_code=status.HTTP_200_OK,
    summary="提卡 (交付账号)",
    description="按平台提取一个 AVAILABLE 账号并标记为已交付。并发安全。",
)
async def deliver_account(
    body: AccountDeliverRequest,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    """提卡接口 — 按平台筛选，使用 SELECT FOR UPDATE SKIP LOCKED.

    Args:
        body: 提卡请求参数 (platform 必填)
        _: API Key 认证
        db: 数据库会话

    Returns:
        ApiResponse: 交付的账号详情 (脱敏)

    Raises:
        HTTPException: 平台不存在或无可用账号
    """
    from sqlalchemy import select

    p = (
        await db.execute(
            select(PlatformConfig.id).where(
                PlatformConfig.platform_key == body.platform,
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
    ).scalar_one_or_none()
    if not p:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Platform '{body.platform}' not found or disabled",
        )

    if body.account_id:
        query = (
            select(Account)
            .where(
                Account.id == body.account_id,
                Account.platform_id == p,
                Account.status == AccountStatus.AVAILABLE,
            )
            .with_for_update()
        )
    else:
        query = (
            select(Account)
            .where(
                Account.platform_id == p,
                Account.status == AccountStatus.AVAILABLE,
            )
            .order_by(Account.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    result = await db.execute(query)
    account: Account | None = result.scalar_one_or_none()

    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No available account found for this platform",
        )

    account.status = AccountStatus.DELIVERED
    account.delivered_at = datetime.now(UTC)
    account.delivered_to = f"api_key:{body.api_key[:8]}..."

    await db.flush()
    await db.refresh(account)

    data = AccountItemResponse.model_validate(account).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


@router.get(
    "/accounts/{account_id:int}",
    response_model=ApiResponse,
    summary="查询账号详情",
    description="通过账号 ID 查询成品账号详情。",
)
async def get_account(
    account_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} not found",
        )
    data = AccountItemResponse.model_validate(account).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


@router.post(
    "/accounts/{account_id:int}/disable",
    response_model=ApiResponse,
    summary="禁用账号",
    description="将账号标记为 BANNED，不再参与分配。",
)
async def disable_account(
    account_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} not found",
        )

    account.status = AccountStatus.BANNED
    await db.flush()
    await db.refresh(account)

    data = AccountItemResponse.model_validate(account).model_dump()
    return ApiResponse(code=0, message="Account disabled", data=data)


@router.post(
    "/accounts/{account_id:int}/enable",
    response_model=ApiResponse,
    summary="启用账号",
    description="将禁用账号恢复为 AVAILABLE，并清空交付标记。",
)
async def enable_account(
    account_id: int,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} not found",
        )

    account.status = AccountStatus.AVAILABLE
    account.delivered_at = None
    account.delivered_to = None
    await db.flush()
    await db.refresh(account)

    data = AccountItemResponse.model_validate(account).model_dump()
    return ApiResponse(code=0, message="Account enabled", data=data)
