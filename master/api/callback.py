"""Worker 回调接口.

接收 Worker 容器的状态回调（REGISTERING / WAITING_CODE / SUCCESS / FAILED 等），
更新任务状态、写入凭证到 Account 表和对应平台账号池表。

Phase 3 新增：Task 2（权益策略分发与状态机串联）
Phase 11 新增：Webhook 回调通知
"""

from datetime import UTC, datetime
import json

from fastapi import APIRouter, Header, HTTPException, status
from loguru import logger as log

from master.api.dependencies import ApiKey, DbSession
from master.api.schemas import (
    TaskCardCredentialResponse,
    TaskProgressResponse,
    TaskResultIngestRequest,
    WorkerCallbackRequest,
    WorkerCallbackResponse,
)
from master.models import Account, TaskLog, PlatformConfig
from master.models.enums import AccountLevel, AccountStatus, TaskStatus

router = APIRouter(tags=["internal"])


async def _send_webhook_notification(
    db: DbSession,
    task: TaskLog,
    status: str,
    account_id: int | None = None,
    error_message: str | None = None,
) -> None:
    """发送 Webhook 通知（非阻塞）.

    Args:
        db: 数据库会话
        task: 任务记录
        status: 任务状态
        account_id: 账号 ID（成功时）
        error_message: 错误信息（失败时）
    """
    webhook_url = task.webhook_url
    if not webhook_url:
        return

    try:
        from master.core.redis_pool import get_redis_client
        from master.services.webhook_service import notify_task_webhook

        platform = await db.get(PlatformConfig, task.platform_id)
        platform_key = platform.platform_key if platform else "unknown"

        # 获取邮箱
        email = None
        if task.email_asset_id:
            from master.models.email_asset import EmailAsset
            email_asset = await db.get(EmailAsset, task.email_asset_id)
            if email_asset:
                email = email_asset.email

        redis_client = await get_redis_client()

        await notify_task_webhook(
            session=db,
            redis_client=redis_client,
            webhook_url=webhook_url,
            task_id=task.id,
            platform=platform_key,
            status=status,
            email=email,
            error_message=error_message,
            account_id=account_id,
        )

        await redis_client.close()

    except Exception as e:
        log.warning(f"[Callback] Webhook 发送失败 task_id={task.id}: {e}")


async def _handle_card_rejection(
    db: DbSession,
    task: TaskLog,
    body: WorkerCallbackRequest,
) -> None:
    """处理信用卡被拒事件，触发熔断器并尝试切换备用卡.

    Args:
        db: 数据库会话
        task: 任务记录
        body: 回调请求体
    """
    from master.services.card_circuit_breaker import get_card_breaker
    from master.models.credit_card import CreditCard

    if not task.credit_card_id:
        return

    try:
        # 获取信用卡信息
        card = await db.get(CreditCard, task.credit_card_id)
        if not card or not card.card_bin:
            return

        # 记录被拒事件，触发熔断检测
        breaker = get_card_breaker()
        result = await breaker.record_card_rejection(
            card_bin=card.card_bin,
            card_id=card.id,
            reason=body.error_message,
        )

        log.info(
            f"[Callback] 信用卡被拒处理完成: card_id={card.id}, "
            f"bin={card.card_bin}, triggered={result.triggered}, "
            f"failures={result.total_failures}/{result.threshold}"
        )

        if result.triggered:
            log.warning(
                f"[Callback] BIN {card.card_bin} 已触发熔断，"
                f"该 BIN 所有卡片已标记为 BLOCKED"
            )

    except Exception as e:
        log.error(f"[Callback] 处理信用卡被拒失败: {e}")


async def apply_worker_callback(
    task_id: int,
    body: WorkerCallbackRequest,
    db: DbSession,
) -> WorkerCallbackResponse:
    """处理 Worker 回调核心逻辑，供 HTTP 与 Stream Consumer 复用。"""
    task = await db.get(TaskLog, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task {task_id} not found")

    task.status = body.status
    if body.sub_status:
        task.sub_status = body.sub_status  # type: ignore[assignment]
    if body.step_detail:
        task.step_detail = body.step_detail  # type: ignore[assignment]
    if body.screenshot_base64:
        task.screenshot_base64 = body.screenshot_base64
    if body.error_message:
        task.error_message = body.error_message

    now = datetime.now(UTC)
    final_statuses = {TaskStatus.SUCCESS, TaskStatus.FAILED, TaskStatus.CODE_FAILED}

    # 处理信用卡被拒事件
    if body.sub_status == "CARD_REJECTED":
        final_statuses.add(TaskStatus.FAILED)
        # 触发信用卡熔断器
        await _handle_card_rejection(db, task, body)

    if body.status in final_statuses:
        task.finished_at = now

    if body.status == TaskStatus.SUCCESS and body.credentials:
        account_data = await _handle_success(db=db, task=task, credentials=body.credentials, card_info=body.card_info, now=now)
        await _update_replenish_stats(db, task, success=True)
        await db.commit()
        # 发送成功 Webhook
        await _send_webhook_notification(
            db, task, status="SUCCESS",
            account_id=account_data.get("account_id"),
        )
        return WorkerCallbackResponse(code=0, message="OK", data=account_data)

    if body.status in (TaskStatus.FAILED, TaskStatus.CODE_FAILED):
        if task.credit_card_id:
            from master.services.card_service import CardService
            from master.core.config import settings
            card_svc = CardService(db, settings.encryption.fernet)
            await card_svc.release_card(task.credit_card_id)
        await _update_replenish_stats(db, task, success=False)
        await db.commit()
        # 发送失败 Webhook
        await _send_webhook_notification(
            db, task, status="FAILED",
            error_message=body.error_message or task.error_message,
        )
        return WorkerCallbackResponse(code=0, message="Task marked as failed", data={"task_id": task_id, "status": body.status})

    await db.commit()
    return WorkerCallbackResponse(code=0, message="OK", data={"task_id": task_id, "status": body.status})


# =============================================================================
# Worker 回调接口
# =============================================================================


@router.get(
    "/task/{task_id}/card-credential",
    response_model=TaskCardCredentialResponse,
    summary="获取任务一次性信用卡凭据",
    description="Worker 通过一次性 TASK_SECRET 拉取任务绑定的信用卡信息，仅允许消费一次。",
)
async def get_task_card_credential(
    task_id: int,
    db: DbSession,
    x_task_secret: str | None = Header(default=None, alias="X-Task-Secret"),
) -> TaskCardCredentialResponse:
    task = await db.get(TaskLog, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task {task_id} not found")
    if not x_task_secret:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing task secret")

    from master.core.config import settings as app_settings
    from master.models.credit_card import CreditCard
    from master.services.task_secret_service import consume_task_secret

    secret_ok = await consume_task_secret(task_id=task_id, provided_secret=x_task_secret)
    if not secret_ok:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired task secret")

    if not task.credit_card_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task has no credit card credential")

    card = await db.get(CreditCard, task.credit_card_id)
    if not card:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credit card not found")

    card_info = card.decrypt_card_info(app_settings.encryption.fernet)
    return TaskCardCredentialResponse(
        task_id=task_id,
        credit_card={
            "card_number": card_info.card_number,
            "expiry_month": card_info.expiry_month,
            "expiry_year": card_info.expiry_year,
            "cvv": card_info.cvv,
            "cardholder_name": card_info.cardholder_name,
            "billing_zip": card_info.billing_zip,
            "billing_country": card_info.billing_country,
            "card_bin": card_info.card_bin,
            "last_four": card_info.last_four,
        },
    )


@router.post(
    "/task-results/consume",
    response_model=WorkerCallbackResponse,
    summary="Worker 结果入队",
    description="Worker 将任务结果写入 Redis Stream，由 Master 后台消费并持久化。",
)
async def ingest_task_result(
    body: TaskResultIngestRequest,
    db: DbSession,
    _: ApiKey | None = None,
) -> WorkerCallbackResponse:
    from master.core.redis_pool import get_redis_client
    from master.services.task_secret_service import consume_task_secret

    if not await consume_task_secret(task_id=body.task_id, provided_secret=body.task_secret):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired task secret")

    redis_client = await get_redis_client()
    await redis_client.xadd(
        "master:task:results",
        {
            "payload": json.dumps(body.payload, ensure_ascii=False),
            "task_id": str(body.task_id),
        },
    )
    return WorkerCallbackResponse(code=0, message="OK", data={"task_id": body.task_id})


@router.post(
    "/task/{task_id}/callback",
    response_model=WorkerCallbackResponse,
    summary="Worker 回调接口",
    description="Worker 在注册流程的关键节点回调 Master，更新任务状态并上报凭证。",
)
async def task_callback(
    task_id: int,
    body: WorkerCallbackRequest,
    db: DbSession,
    _: ApiKey | None = None,
) -> WorkerCallbackResponse:
    return await apply_worker_callback(task_id=task_id, body=body, db=db)


async def _handle_success(
    db,
    task: TaskLog,
    credentials: dict,
    card_info: dict | None,
    now: datetime,
) -> dict:
    platform_key = credentials.get("platform_key", "cursor")
    email = credentials.get("email", "")
    access_token = credentials.get("access_token") or credentials.get("bearer_token")
    machine_id = credentials.get("machine_id", "")
    token_imported_at_str = credentials.get("token_imported_at")
    trial_end_date_str = credentials.get("trial_end_date")
    account_level = credentials.get("account_level", AccountLevel.PRO_TRIAL.value)

    token_imported_at = (
        datetime.fromisoformat(token_imported_at_str.replace("Z", "+00:00"))
        if token_imported_at_str
        else now
    )
    trial_end_date = (
        datetime.fromisoformat(trial_end_date_str.replace("Z", "+00:00"))
        if trial_end_date_str
        else None
    )

    if task.email_asset_id:
        from master.models.email_asset import EmailAsset
        from master.models.enums import EmailAssetStatus

        email_asset = await db.get(EmailAsset, task.email_asset_id)
        if email_asset:
            email_asset.status = EmailAssetStatus.IN_USE
            email_asset.last_used_at = now

    if task.credit_card_id:
        from master.services.card_service import CardService
        from master.core.config import settings

        card_svc = CardService(db, settings.encryption.fernet)
        await card_svc.mark_card_used(task.credit_card_id)

    account = Account(
        platform_id=task.platform_id,
        email=email,
        password_encrypted="",
        account_level=account_level,
        status=AccountStatus.AVAILABLE,
        access_token=access_token,
        access_token_imported_at=token_imported_at,
        session_cookies=credentials.get("session_cookies"),
        local_storage=credentials.get("local_storage"),
        trial_end_date=trial_end_date,
        task_log_id=task.id,
        email_asset_id=task.email_asset_id,
        credit_card_id=getattr(task, "credit_card_id", None),
    )
    db.add(account)
    await db.flush()
    await db.refresh(account)

    pool_data = await _write_platform_pool(
        db=db,
        account=account,
        platform_key=platform_key,
        credentials=credentials,
        token_imported_at=token_imported_at,
        now=now,
        fingerprint=credentials.get("fingerprint"),
    )

    task.account_id = account.id
    task.status = TaskStatus.SUCCESS
    task.finished_at = now

    return {
        "task_id": task.id,
        "account_id": account.id,
        "pool_id": pool_data["pool_id"],
        "pool_type": pool_data["pool_type"],
    }


async def _update_replenish_stats(
    db,
    task: TaskLog,
    success: bool,
) -> None:
    from sqlalchemy import update

    from master.models.platform_config import PlatformConfig

    if task.source != "auto_replenish" or not task.platform_id:
        return

    try:
        if success:
            stmt = (
                update(PlatformConfig)
                .where(PlatformConfig.id == task.platform_id)
                .values(replenish_success_count=PlatformConfig.replenish_success_count + 1)
            )
        else:
            stmt = (
                update(PlatformConfig)
                .where(PlatformConfig.id == task.platform_id)
                .values(replenish_fail_count=PlatformConfig.replenish_fail_count + 1)
            )
        await db.execute(stmt)
    except Exception:
        log.warning(
            f"[Callback] Failed to update replenish stats: "
            f"platform_id={task.platform_id} success={success}"
        )


async def _write_platform_pool(
    db,
    account: Account,
    platform_key: str,
    credentials: dict,
    token_imported_at: datetime,
    now: datetime,
    fingerprint: dict | None = None,
) -> dict:
    if platform_key == "cursor":
        from datetime import timedelta

        from master.models.cursor_account_pool import CursorAccountPool

        machine_id = credentials.get("machine_id", "")
        token_expires_at = token_imported_at + timedelta(hours=24)

        pool = CursorAccountPool(
            account_id=account.id,
            machine_id=machine_id,
            token_imported_at=token_imported_at,
            token_expires_at=token_expires_at,
            credit_base=2000,
            credit_remaining=2000,
            credit_total_spent=0,
            credit_overage_pct=0.5,
            last_success_at=now,
            # 存储注册时的设备指纹
            registration_proxy_endpoint=fingerprint.get("proxy_endpoint") if fingerprint else None,
            registration_user_agent=fingerprint.get("user_agent") if fingerprint else None,
            registration_viewport=fingerprint.get("viewport") if fingerprint else None,
            registration_screen_resolution=fingerprint.get("screen_resolution") if fingerprint else None,
            registration_timezone=fingerprint.get("timezone") if fingerprint else None,
            registration_language=fingerprint.get("language") if fingerprint else None,
            registration_platform=fingerprint.get("platform") if fingerprint else None,
            registration_webgl_vendor=fingerprint.get("webgl_vendor") if fingerprint else None,
            registration_webgl_renderer=fingerprint.get("webgl_renderer") if fingerprint else None,
            registration_canvas_fingerprint=fingerprint.get("canvas_fingerprint") if fingerprint else None,
            registration_fonts=fingerprint.get("fonts") if fingerprint else None,
            registration_plugins=fingerprint.get("plugins") if fingerprint else None,
            registration_hardware_concurrency=fingerprint.get("hardware_concurrency") if fingerprint else None,
            registration_device_memory=fingerprint.get("device_memory") if fingerprint else None,
        )
        db.add(pool)
        await db.flush()
        await db.refresh(pool)
        return {"pool_id": pool.id, "pool_type": "cursor_account_pools"}

    elif platform_key == "windsurf":
        from master.models.windsurf_account_pool import WindsurfAccountPool

        pool = WindsurfAccountPool(
            account_id=account.id,
            last_success_at=now,
            # 存储注册时的设备指纹
            registration_proxy_endpoint=fingerprint.get("proxy_endpoint") if fingerprint else None,
            registration_user_agent=fingerprint.get("user_agent") if fingerprint else None,
            registration_viewport=fingerprint.get("viewport") if fingerprint else None,
            registration_screen_resolution=fingerprint.get("screen_resolution") if fingerprint else None,
            registration_timezone=fingerprint.get("timezone") if fingerprint else None,
            registration_language=fingerprint.get("language") if fingerprint else None,
            registration_platform=fingerprint.get("platform") if fingerprint else None,
            registration_webgl_vendor=fingerprint.get("webgl_vendor") if fingerprint else None,
            registration_webgl_renderer=fingerprint.get("webgl_renderer") if fingerprint else None,
            registration_canvas_fingerprint=fingerprint.get("canvas_fingerprint") if fingerprint else None,
            registration_fonts=fingerprint.get("fonts") if fingerprint else None,
            registration_plugins=fingerprint.get("plugins") if fingerprint else None,
            registration_hardware_concurrency=fingerprint.get("hardware_concurrency") if fingerprint else None,
            registration_device_memory=fingerprint.get("device_memory") if fingerprint else None,
        )
        db.add(pool)
        await db.flush()
        await db.refresh(pool)
        return {"pool_id": pool.id, "pool_type": "windsurf_account_pools"}

    else:
        raise ValueError(f"Unknown platform_key: {platform_key}")


@router.get(
    "/task/{task_id}/progress",
    response_model=TaskProgressResponse,
    summary="查询任务进度",
    description="根据任务 ID 查询当前进度（状态、子状态、step_detail）。",
)
async def get_task_progress(
    task_id: int,
    db: DbSession,
) -> TaskProgressResponse:
    task = await db.get(TaskLog, task_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found",
        )

    elapsed: float | None = None
    if task.started_at and task.finished_at:
        delta = task.finished_at - task.started_at
        elapsed = delta.total_seconds()
    elif task.started_at:
        delta = datetime.now(UTC) - task.started_at
        elapsed = delta.total_seconds()

    return TaskProgressResponse(
        task_id=task.id,
        status=task.status,
        sub_status=getattr(task, "sub_status", None),
        step_detail=getattr(task, "step_detail", None),
        started_at=task.started_at,
        finished_at=task.finished_at,
        elapsed_seconds=elapsed,
    )
