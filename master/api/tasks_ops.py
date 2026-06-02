"""Task 辅助路由.

拆分自 `tasks.py`，包含账号提取、任务重试和状态更新接口。
队列统计由 `monitor.py` 统一提供，避免同一接口重复注册。
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from master.api.dependencies import ApiKey, DbSession, RedisClient
from master.api.schemas import AccountItemResponse, ApiResponse, TaskStatusUpdateRequest
from master.models import Account, PlatformConfig, TaskLog
from master.models.enums import AccountStatus, PlatformStatus, TaskStatus
from master.services.queue_service import TaskAlreadyQueuedError, TaskQueueError, TaskQueueService
from master.services.task_status_service import normalize_task_status, validate_task_status_transition

router = APIRouter()


@router.get(
    "/accounts/fetch",
    response_model=ApiResponse,
    status_code=status.HTTP_200_OK,
    summary="按平台提取可用账号",
    description="从池中提取一个 AVAILABLE 账号，按平台精确筛选。并发安全。",
)
async def fetch_account(
    _: ApiKey,
    db: DbSession,
    platform: str,
) -> ApiResponse:
    """按平台提取可用账号 — 使用 FOR UPDATE SKIP LOCKED."""
    from sqlalchemy import select

    p = (
        await db.execute(
            select(PlatformConfig.id).where(
                PlatformConfig.platform_key == platform,
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
    ).scalar_one_or_none()
    if not p:
        return ApiResponse(code=400, message=f"Platform '{platform}' not found or disabled")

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
    account: Account | None = (await db.execute(query)).scalar_one_or_none()

    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No available account found for this platform",
        )

    account.status = AccountStatus.DELIVERED
    account.delivered_at = datetime.now(UTC)

    await db.flush()
    await db.refresh(account)

    data = AccountItemResponse.model_validate(account).model_dump()
    return ApiResponse(code=0, message="OK", data=data)


@router.post(
    "/tasks/{task_id}/retry",
    response_model=ApiResponse,
    summary="重试任务",
    description="将失败任务重新加入 Redis 异步队列。",
)
async def retry_task(
    task_id: int,
    _: ApiKey,
    db: DbSession,
    redis_client: RedisClient,
) -> ApiResponse:
    from master.core.config import settings
    from master.models.email_asset import EmailAsset
    from master.models.enums import EmailAssetStatus

    task = await db.get(TaskLog, task_id)
    if not task:
        return ApiResponse(code=404, message=f"Task {task_id} not found")

    current_status = normalize_task_status(task.status)
    if current_status not in {TaskStatus.FAILED.value, TaskStatus.CRASHED.value}:
        return ApiResponse(code=400, message=f"Task {task_id} cannot be retried from status {task.status}")

    email_asset = None
    if task.email_asset_id:
        email_asset = await db.get(EmailAsset, task.email_asset_id)
        if email_asset and email_asset.status != EmailAssetStatus.AVAILABLE:
            email_asset.status = EmailAssetStatus.ASSIGNED
            email_asset.assigned_at = datetime.now(UTC)

    platform = await db.get(PlatformConfig, task.platform_id)
    if not platform:
        return ApiResponse(code=404, message=f"Platform for task {task_id} not found")
    if not email_asset:
        return ApiResponse(code=400, message=f"Task {task_id} has no reusable email asset")

    queue_service = TaskQueueService(redis_client)
    fernet = settings.encryption.fernet
    email_password = email_asset.decrypt_password(fernet)

    try:
        await queue_service.enqueue_register_task_or_raise(
            task_id=task.id,
            platform=platform.platform_key,
            email=email_asset.email,
            email_password=email_password,
            email_asset_id=email_asset.id,
            proxy_url=email_asset.proxy_url or "",
            captcha_api_key=settings.captcha.api_key,
            captcha_provider=settings.captcha.provider,
            webhook_url=task.webhook_url or "",
            master_api_url=f"http://{settings.api_host}:{settings.api_port}",
            api_key=settings.api_key,
            replenish=task.source == "auto_replenish",
            platform_key=platform.platform_key,
            mail_sender=getattr(platform, "mail_sender", "") or "",
            mail_keyword=getattr(platform, "mail_keyword", "") or "",
            promo_code=getattr(platform, "promo_code", "") or "",
            upgrade_strategy=getattr(platform, "upgrade_strategy", "NONE") or "NONE",
            credit_card_id=task.credit_card_id or 0,
        )
    except TaskAlreadyQueuedError:
        return ApiResponse(code=409, message=f"Task {task_id} already queued")
    except TaskQueueError:
        return ApiResponse(code=503, message=f"Failed to enqueue task {task_id}")

    task.status = TaskStatus.PENDING.value
    task.retry_count = (task.retry_count or 0) + 1
    task.error_message = None
    task.screenshot_base64 = None
    task.step_detail = None
    task.sub_status = None
    task.started_at = None
    task.finished_at = None
    task.updated_at = datetime.now(UTC)

    await db.commit()

    return ApiResponse(code=0, message="OK", data={"task_id": task_id, "status": task.status, "retry_count": task.retry_count})


@router.patch(
    "/tasks/{task_id}",
    response_model=ApiResponse,
    summary="更新任务状态",
    description="由 Worker 内部调用，更新任务状态和相关信息。",
)
async def update_task_status(
    task_id: int,
    body: TaskStatusUpdateRequest,
    _: ApiKey,
    db: DbSession,
) -> ApiResponse:
    task = await db.get(TaskLog, task_id)
    if not task:
        return ApiResponse(code=404, message=f"Task {task_id} not found")

    if body.status is not None:
        next_status = normalize_task_status(body.status)
        if next_status not in TaskStatus._value2member_map_:
            return ApiResponse(code=400, message=f"Invalid task status: {body.status}")
        current_status = normalize_task_status(task.status)
        validate_task_status_transition(current_status, next_status)
        if next_status != current_status:
            task.status = next_status
    if body.container_id is not None:
        task.container_id = body.container_id
    if body.machine_id is not None:
        task.machine_id = body.machine_id
    if body.error_message is not None:
        task.error_message = body.error_message
    if body.source is not None:
        task.source = body.source
    if body.refresh_token is not None:
        task.error_message = None
    if body.finished_at is not None:
        task.finished_at = body.finished_at
    elif body.status is not None and normalize_task_status(body.status) in {TaskStatus.SUCCESS.value, TaskStatus.FAILED.value, TaskStatus.CRASHED.value}:
        task.finished_at = datetime.now(UTC)

    task.updated_at = datetime.now(UTC)
    await db.flush()
    await db.commit()
    return ApiResponse(code=0, message="OK", data=TaskStatusUpdateRequest.model_validate(body).model_dump())
