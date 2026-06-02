"""Task 任务路由.

提供任务创建与查询接口。任务通过 Redis 异步队列执行。
"""

from datetime import UTC, datetime

from fastapi import APIRouter, status
from loguru import logger as log

from master.api.dependencies import ApiKey, DbSession, RedisClient
from master.api.schemas import (
    ApiResponse,
    TaskCreateRequest,
    TaskCreateResponse,
    TaskCreateStats,
    TaskCreateSuccessResponse,
    TaskItemResponse,
)
from master.models import PlatformConfig, TaskLog
from master.models.enums import PlatformStatus, TaskStatus
from master.services.queue_service import (
    TaskAlreadyQueuedError,
    TaskQueueError,
    TaskQueueService,
)
from master.services.task_secret_service import create_task_secret
from master.services.task_compensation import rollback_task_creation

router = APIRouter()


@router.post(
    "/tasks",
    response_model=ApiResponse,
    status_code=status.HTTP_201_CREATED,
    summary="创建注册任务",
    description="批量创建指定平台的注册任务，进入 Redis 异步队列等待 Worker 执行。",
)
async def create_task(
    body: TaskCreateRequest,
    _: ApiKey,
    db: DbSession,
    redis_client: RedisClient,
) -> ApiResponse:
    """创建注册任务并提交队列."""
    from sqlalchemy import select
    from master.core.config import settings
    from master.models.email_asset import EmailAsset
    from master.models.enums import EmailAssetStatus

    query = select(PlatformConfig).where(
        PlatformConfig.platform_key == body.platform,
        PlatformConfig.status == PlatformStatus.ENABLED,
    )
    platform = (await db.execute(query)).scalar_one_or_none()
    if not platform:
        return ApiResponse(code=status.HTTP_400_BAD_REQUEST, message=f"Platform '{body.platform}' not found or disabled")

    email_rows = (
        await db.execute(
            select(EmailAsset)
            .where(
                EmailAsset.status == EmailAssetStatus.AVAILABLE,
                (EmailAsset.platform_key.is_(None)) | (EmailAsset.platform_key == body.platform),
            )
            .order_by(EmailAsset.assigned_at.asc().nullsfirst())
            .limit(body.quantity)
        )
    ).scalars().all()

    if len(email_rows) < body.quantity:
        return ApiResponse(code=status.HTTP_400_BAD_REQUEST, message=f"可用邮箱资产不足: 需要 {body.quantity} 个，仅剩 {len(email_rows)} 个")

    queue_service = TaskQueueService(redis_client)
    fernet = settings.encryption.fernet
    task_objs: list[TaskLog] = []
    stats = TaskCreateStats()
    mail_sender = getattr(platform, "mail_sender", "") or ""
    mail_keyword = getattr(platform, "mail_keyword", "") or ""
    promo_code = getattr(platform, "promo_code", "") or ""
    upgrade_strategy = getattr(platform, "upgrade_strategy", "NONE") or "NONE"

    for email_asset in email_rows:
        email_password = email_asset.decrypt_password(fernet)
        card_info: dict | None = None
        card_id: int = 0
        if upgrade_strategy == "REQUIRE_CARD":
            from master.services.card_service import CardService

            card_svc = CardService(db, fernet)
            card_result = await card_svc.get_card_for_task(platform_id=platform.id, strategy=upgrade_strategy)
            if not card_result:
                stats.skipped_count += 1
                log.warning(f"跳过任务创建: 平台={body.platform} email={email_asset.email} reason=无可用信用卡")
                continue
            card_id = card_result.card_id
            card_info = {
                "card_number": card_result.card_info.card_number,
                "expiry_month": card_result.card_info.expiry_month,
                "expiry_year": card_result.card_info.expiry_year,
                "cvv": card_result.card_info.cvv,
                "cardholder_name": card_result.card_info.cardholder_name,
                "billing_zip": card_result.card_info.billing_zip,
                "billing_country": card_result.card_info.billing_country,
                "card_bin": card_result.card_info.card_bin,
                "last_four": card_result.card_info.last_four,
            }

        task = TaskLog(
            platform_id=platform.id,
            email_asset_id=email_asset.id,
            status=TaskStatus.PENDING.value,
            webhook_url=body.webhook_url,
            phone=body.phone,  # 保存手机号
        )
        db.add(task)
        email_asset.status = EmailAssetStatus.ASSIGNED
        email_asset.assigned_at = datetime.now(UTC)
        if upgrade_strategy == "REQUIRE_CARD":
            task.credit_card_id = card_id

        await db.flush()
        await db.refresh(task)

        # 获取代理（使用 Evomi 动态代理）
        # 优先级：EmailAsset.proxy_url > 手机号归属地 > 信用卡地区 > 默认美国
        from master.services.evomi_proxy_service import get_proxy_for_registration
        proxy_result = await get_proxy_for_registration(
            session=db,
            email_asset_id=email_asset.id,
            phone=body.phone,
            credit_card_id=card_id if card_id else None,
        )
        proxy_url = proxy_result.proxy_url or ""
        proxy_country = proxy_result.country

        # 记录代理国家
        if proxy_country:
            task.proxy_country = proxy_country

        task_secret = await create_task_secret(task.id)
        try:
            await queue_service.enqueue_register_task_or_raise(
                task_id=task.id,
                platform=body.platform,
                email=email_asset.email,
                email_password=email_password,
                email_asset_id=email_asset.id,
                proxy_url=proxy_url,
                captcha_api_key=settings.captcha.api_key,
                captcha_provider=settings.captcha.provider,
                webhook_url=body.webhook_url,
                master_api_url=f"http://{settings.api_host}:{settings.api_port}",
                api_key=settings.api_key,
                replenish=False,
                platform_key=body.platform,
                mail_sender=mail_sender,
                mail_keyword=mail_keyword,
                promo_code=promo_code,
                upgrade_strategy=upgrade_strategy,
                credit_card_id=card_id,
                task_secret=task_secret,
            )
        except TaskAlreadyQueuedError:
            stats.conflict_count += 1
            await rollback_task_creation(db, task, email_asset, "任务已在队列中")
            continue
        except TaskQueueError:
            stats.failed_count += 1
            await rollback_task_creation(db, task, email_asset, "队列入队异常")
            continue

        task.status = TaskStatus.QUEUED.value
        stats.queued_count += 1
        task_objs.append(task)

    await db.commit()

    return ApiResponse(
        code=0,
        message="OK",
        data=TaskCreateResponse(
            success=TaskCreateSuccessResponse(task_ids=[t.id for t in task_objs], total=body.quantity),
            stats=stats,
        ).model_dump(),
    )


@router.get(
    "/tasks",
    response_model=ApiResponse,
    summary="查询任务列表",
    description="分页查询任务流水记录，可按平台标识过滤。",
)
async def list_tasks(_: ApiKey, db: DbSession, limit: int = 20, offset: int = 0, platform: str | None = None) -> ApiResponse:
    from sqlalchemy import func, select

    platform_id: int | None = None
    if platform:
        p = (await db.execute(select(PlatformConfig.id).where(PlatformConfig.platform_key == platform, PlatformConfig.status == PlatformStatus.ENABLED))).scalar_one_or_none()
        if not p:
            return ApiResponse(code=400, message=f"Platform '{platform}' not found or disabled")
        platform_id = p

    count_q = select(func.count(TaskLog.id))
    query = select(TaskLog)
    if platform_id:
        count_q = count_q.where(TaskLog.platform_id == platform_id)
        query = query.where(TaskLog.platform_id == platform_id)

    total = (await db.execute(count_q)).scalar() or 0
    rows = (await db.execute(query.order_by(TaskLog.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    items = [TaskItemResponse.model_validate(r).model_dump() for r in rows]
    return ApiResponse(code=0, message="OK", data={"total": total, "items": items})


@router.get(
    "/tasks/{task_id}",
    response_model=ApiResponse,
    summary="查询单个任务",
    description="根据任务 ID 查询任务详情。",
)
async def get_task(task_id: int, _: ApiKey, db: DbSession) -> ApiResponse:
    task = await db.get(TaskLog, task_id)
    if not task:
        return ApiResponse(code=404, message=f"Task {task_id} not found")
    return ApiResponse(code=0, message="OK", data=TaskItemResponse.model_validate(task).model_dump())
