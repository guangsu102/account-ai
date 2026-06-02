"""Arq Worker 任务处理逻辑 (Job Functions).

提供注册任务和 Token 刷新任务的处理函数，由 Arq Worker 异步调用。
每个函数作为独立 Job 消费 Redis 队列中的任务，执行后调用 DockerScheduler 启动容器。

设计要点：
- 平台无关：通过 payload.platform 分流到 Cursor / Windsurf 处理分支
- 与 DockerScheduler 解耦：仅生成 WorkerEnv 传递给调度器
- 幂等性：基于 task_id 的幂等保护（队列服务层保证）
- 错误重试：Arq 内置 retry，支持指数退避
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from tenacity import retry, wait_exponential, stop_after_attempt

from master.core.config import settings
from master.core.logging import log
from master.core.redis_pool import pool
from master.models.enums import TaskStatus
from master.services.queue_service import TaskType
from master.services.container_dispatcher import dispatch_register_task, dispatch_refresh_task


# =============================================================================
# Job Functions（Arq Worker 入口点）
# =============================================================================


async def process_register_task(ctx: dict, job_id: str) -> dict[str, Any]:
    """处理注册任务（Job Function）.

    从 Redis 队列取出任务，调用 DockerScheduler 启动 Worker 容器执行 RPA 注册。

    Arq 配置：
        函数名即为 Job 名称，用于 enqueue_job("process_register_task", ...)
        但本项目中我们直接使用 rpush 手动队列（非 arq.enqueue_job），
        所以此函数由 process_queue 从队列中弹出后调用。

    Args:
        ctx: Arq 上下文字典（包含 redis 连接等信息）
        job_id: 任务 ID（在队列中顺序递增）

    Returns:
        dict: 任务执行结果 {container_id, machine_id, task_id}
    """
    redis = ctx["redis"]

    # 从队列头部弹出一个任务
    raw_data = await redis.lpop("master:register_queue")
    if not raw_data:
        log.warning("队列为空，无任务可处理")
        return {"status": "skipped", "reason": "empty_queue"}

    # 反序列化任务负载
    if isinstance(raw_data, bytes):
        raw_data = raw_data.decode("utf-8")
    job_data: dict[str, Any] = json.loads(raw_data)

    task_id = job_data.get("task_id", 0)
    platform = job_data.get("platform", "cursor")
    email = job_data.get("email", "")
    email_password = _decrypt_if_needed(job_data.get("email_password", ""))
    proxy_url = job_data.get("proxy_url", "")
    captcha_api_key = _decrypt_if_needed(job_data.get("captcha_api_key", ""))
    captcha_provider = job_data.get("captcha_provider", "2captcha")
    master_api_url = job_data.get("master_api_url", "http://host.docker.internal:8000")
    api_key = _decrypt_if_needed(job_data.get("api_key", ""))
    replenish = job_data.get("replenish", False)

    # Task 1: 平台配置参数
    platform_key = job_data.get("platform_key", platform)
    mail_sender = job_data.get("mail_sender", "")
    mail_keyword = job_data.get("mail_keyword", "")
    promo_code = job_data.get("promo_code", "")
    upgrade_strategy = job_data.get("upgrade_strategy", "NONE")

    # Task 4: 资产关联
    email_asset_id = job_data.get("email_asset_id", 0)

    # 信用卡信息 (REQUIRE_CARD 策略时传递)
    credit_card_info = job_data.get("credit_card_info")

    # 任务密钥 (用于 Worker 向 Master 拉取敏感凭据)
    task_secret = job_data.get("task_secret", "")

    # 信用卡信息序列化为 JSON（用于环境变量传递）
    credit_card_json = ""
    if credit_card_info:
        credit_card_json = json.dumps(credit_card_info)

    log.info(
        f"[Job {job_id}] 处理注册任务: task_id={task_id} platform={platform} "
        f"email={email} replenish={replenish} email_asset_id={email_asset_id} "
        f"card={'Yes(' + str(credit_card_info.get('last_four') if credit_card_info else '') + ')' if credit_card_info else 'No'}"
    )

    # 为 Cursor 平台生成 machine_id（无论是否已有，REFRESH_TOKEN 时可能复用）
    machine_id = job_data.get("machine_id", "") or _generate_machine_id()

    try:
        container_id = await dispatch_register_task(
            task_id=task_id,
            email=email,
            email_password=email_password,
            proxy_url=proxy_url,
            machine_id=machine_id,
            master_api_url=master_api_url,
            api_key=api_key,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            platform_key=platform_key,
            mail_sender=mail_sender,
            mail_keyword=mail_keyword,
            promo_code=promo_code,
            upgrade_strategy=upgrade_strategy,
            email_asset_id=email_asset_id,
            credit_card_json=credit_card_json,
            task_secret=task_secret,
        )

        container = type("ContainerRef", (), {"id": container_id})()

        log.info(
            f"[Job {job_id}] 容器启动成功: container_id={container.id} "
            f"task_id={task_id} machine_id={machine_id}"
        )

        # 更新任务主状态为 REGISTERING（通过 Master API）
        # 注意：这里直接操作 DB 会跨越进程边界，改用 Master API
        await _update_task_status(
            master_api_url=master_api_url,
            api_key=api_key,
            task_id=task_id,
            status=TaskStatus.REGISTERING.value,
            container_id=container.id,
            machine_id=machine_id,
        )

        return {
            "status": "dispatched",
            "container_id": container.id,
            "machine_id": machine_id,
            "task_id": task_id,
            "platform": platform,
            "replenish": replenish,
        }

    except Exception as e:
        log.exception(f"[Job {job_id}] 启动容器失败: task_id={task_id} error={e}")
        # 移除幂等保护标记，允许重试
        await redis.delete(f"task:queued:{task_id}")
        raise


async def process_refresh_token_task(ctx: dict, job_id: str) -> dict[str, Any]:
    """处理 Token 刷新任务（Job Function）.

    启动 Worker 容器重新登录账号，从 SQLite 提取新 token 并上报 Master。

    Args:
        ctx: Arq 上下文
        job_id: 任务 ID

    Returns:
        dict: 刷新结果 {success, machine_id, access_token, logs}
    """
    redis = ctx["redis"]

    raw_data = await redis.lpop("master:refresh_token_queue")
    if not raw_data:
        log.warning("Token 刷新队列为空")
        return {"status": "skipped", "reason": "empty_queue"}

    if isinstance(raw_data, bytes):
        raw_data = raw_data.decode("utf-8")
    job_data: dict[str, Any] = json.loads(raw_data)

    account_id = job_data.get("task_id", 0)
    email = job_data.get("email", "")
    password = _decrypt_if_needed(job_data.get("password", ""))
    email_password = _decrypt_if_needed(job_data.get("email_password", ""))
    proxy_url = job_data.get("proxy_url", "")
    captcha_api_key = _decrypt_if_needed(job_data.get("captcha_api_key", ""))
    captcha_provider = job_data.get("captcha_provider", "2captcha")
    master_api_url = job_data.get("master_api_url", "http://host.docker.internal:8000")
    api_key = _decrypt_if_needed(job_data.get("api_key", ""))
    machine_id = job_data.get("machine_id", "")

    log.info(f"[Job {job_id}] 处理 Token 刷新任务: account_id={account_id}")

    if not machine_id:
        machine_id = _generate_machine_id()

    try:
        result = await dispatch_refresh_task(
            account_id=account_id,
            email=email,
            password=password,
            proxy_url=proxy_url,
            master_api_url=master_api_url,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            machine_id=machine_id,
            timeout_seconds=300,
        )

        if result and result.success:
            log.info(
                f"[Job {job_id}] Token 刷新成功: account_id={account_id} "
                f"machine_id={result.machine_id}"
            )
            await _update_task_status(
                master_api_url=master_api_url,
                api_key=api_key,
                task_id=account_id,
                status=TaskStatus.SUCCESS.value,
                refresh_token=result.access_token,
                machine_id=result.machine_id,
            )
            return {
                "status": "success",
                "machine_id": result.machine_id,
                "access_token": result.access_token,
                "logs": result.logs,
            }
        else:
            log.warning(f"[Job {job_id}] Token 刷新失败: account_id={account_id}")
            await _update_task_status(
                master_api_url=master_api_url,
                api_key=api_key,
                task_id=account_id,
                status=TaskStatus.FAILED.value,
                error_message=result.logs if result else "unknown",
            )
            return {"status": "failed", "logs": result.logs if result else "unknown"}

    except Exception as e:
        log.exception(f"[Job {job_id}] Token 刷新异常: account_id={account_id} error={e}")
        await redis.delete(f"task:queued:{account_id}")
        raise


# =============================================================================
# 辅助函数
# =============================================================================


def _generate_machine_id() -> str:
    """生成 Cursor 设备标识（32 位十六进制字符串）."""
    return secrets.token_hex(16)


def _decrypt_if_needed(value: str) -> str:
    """兼容解密由 Master 加密后的队列字段。"""
    if not value:
        return ""
    try:
        return settings.encryption.fernet.decrypt(value.encode()).decode()
    except Exception:
        return value


async def _update_task_status(
    master_api_url: str,
    api_key: str,
    task_id: int,
    status: str,
    **extra_fields: Any,
) -> None:
    """通过 Master API 更新任务状态.

    Args:
        master_api_url: Master API 地址
        api_key: API 密钥
        task_id: 任务 ID
        status: 任务主状态（使用 `TaskStatus` 语义）
        **extra_fields: 额外字段（container_id, machine_id, refresh_token 等）
    """
    import httpx

    payload = {"status": status, **extra_fields}
    if status in {TaskStatus.SUCCESS.value, TaskStatus.FAILED.value, TaskStatus.CRASHED.value}:
        payload.setdefault("finished_at", datetime.now(UTC).isoformat())

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.patch(
                f"{master_api_url}/api/v1/tasks/{task_id}",
                json=payload,
                headers={"X-Api-Key": api_key},
            )
            if response.status_code == 200:
                log.debug(f"任务 {task_id} 主状态已更新为 {status}")
            else:
                log.warning(
                    f"更新任务 {task_id} 主状态失败: HTTP {response.status_code}")
    except Exception as e:
        log.warning(f"更新任务 {task_id} 主状态时发生网络错误: {e}")


# =============================================================================
# Arq Worker Settings（供 arq_worker.py 使用）
# =============================================================================


def create_worker_settings() -> dict:
    """创建 Arq Worker 配置字典.

    Returns:
        dict: 传入 Worker(coroutine, settings) 的配置
    """
    return {
        "redis_host": "localhost",  # 会被 Arq 覆盖为实际连接地址
        "redis_port": 6379,
        "redis_database": 0,
        "burst": False,
        "max_jobs": 10,
        "keep_result": 3600,  # 保留结果 1 小时
        "timeout": 600,  # 单个任务超时 10 分钟
        "graceful_timeout": 30,
    }


# =============================================================================
# 定时任务：账号池自动补充（已迁移至 pool_replenishment_scheduler.py）
# =============================================================================
# 注意：以下函数已被 master.services.pool_replenishment_scheduler.PoolReplenishmentScheduler
# 替代（APScheduler 驱动，支持各平台独立间隔控制）。
# Arq Cron 已禁用 (arq_worker.py cron_settings)，保留此函数避免导入错误。
# Phase 9: 2026-04-24


async def check_pool_replenishment(ctx: dict) -> dict:
    """定时检查账号池并触发补号任务.

    由 Arq Cron 触发，每分钟执行一次。
    遍历所有启用的平台，检查可用账号数是否低于 pool_min_size，
    低于则生成补号任务写入 Redis 队列。

    Args:
        ctx: Arq 上下文

    Returns:
        dict: 检查结果
    """
    from sqlalchemy import select

    # 懒加载导入，避免循环依赖
    from master.core.database import async_session_maker
    from master.models.platform_config import PlatformConfig

    log.info("执行账号池自动补充检查...")

    async with pool.get() as redis_client:
        queue_service_placeholder = None  # 复用 rpush 逻辑

    try:
        from master.services.queue_service import TaskQueueService

        async with pool.get() as redis_client:
            queue_service = TaskQueueService(redis_client)

        async with async_session_maker() as db:
            result = await db.execute(
                select(PlatformConfig).where(PlatformConfig.pool_enabled == True)  # noqa: E712
            )
            platforms = result.scalars().all()

        replenished_count = 0
        for platform in platforms:
            pool_size = await _get_pool_size(platform.platform_key)
            if pool_size < platform.pool_min_size:
                batch_size = min(
                    platform.pool_batch_size,
                    platform.pool_max_size - pool_size,
                )
                if batch_size > 0:
                    await _dispatch_replenish_tasks(
                        platform=platform.platform_key,
                        batch_size=batch_size,
                        queue_service=queue_service,
                    )
                    replenished_count += 1
                    log.info(
                        f"触发补号: platform={platform.platform_key} "
                        f"当前池大小={pool_size} 补充批次={batch_size}"
                    )

        return {
            "status": "completed",
            "platforms_checked": len(platforms),
            "replenishments_triggered": replenished_count,
        }

    except Exception as e:
        log.exception(f"账号池补充检查失败: {e}")
        return {"status": "error", "error": str(e)}


async def _get_pool_size(platform_key: str) -> int:
    """查询指定平台的当前可用账号数."""
    from sqlalchemy import select, func
    from sqlalchemy.ext.asyncio import AsyncSession

    from master.core.database import async_session_maker
    from master.models import Account, PlatformConfig
    from master.models.enums import AccountStatus, PlatformStatus

    async with async_session_maker() as db:
        p = (
            await db.execute(
                select(PlatformConfig.id).where(
                    PlatformConfig.platform_key == platform_key,
                    PlatformConfig.status == PlatformStatus.ENABLED,
                )
            )
        ).scalar_one_or_none()
        if not p:
            return 0

        count = (
            await db.execute(
                select(func.count(Account.id)).where(
                    Account.platform_id == p,
                    Account.status == AccountStatus.AVAILABLE,
                )
            )
        ).scalar() or 0
        return count


async def _dispatch_replenish_tasks(
    platform: str,
    batch_size: int,
    queue_service: Any,  # TaskQueueService
) -> None:
    """分发补号任务到队列.

    从账号资产中随机选取 batch_size 个未使用的邮箱，
    为每个邮箱创建注册任务并写入队列。

    Args:
        platform: 平台标识
        batch_size: 需要创建的补号任务数
        queue_service: 队列服务实例
    """
    from sqlalchemy import select

    from master.core.database import async_session_maker
    from master.core.config import settings
    from master.models.email_asset import EmailAsset
    from master.models.enums import EmailAssetStatus
    from master.models.task_log import TaskLog
    from master.models.platform_config import PlatformConfig
    from master.models.enums import PlatformStatus

    async with async_session_maker() as db:
        # 获取平台配置（读取 mail_sender / mail_keyword / promo_code / upgrade_strategy）
        p_config = (
            await db.execute(
                select(PlatformConfig).where(
                    PlatformConfig.platform_key == platform,
                    PlatformConfig.status == PlatformStatus.ENABLED,
                )
            )
        ).scalar_one_or_none()

        # 获取平台 ID
        platform_id = p_config.id if p_config else 0

        # 提取平台参数
        mail_sender = getattr(p_config, "mail_sender", "") or ""
        mail_keyword = getattr(p_config, "mail_keyword", "") or ""
        promo_code = getattr(p_config, "promo_code", "") or ""
        upgrade_strategy = getattr(p_config, "upgrade_strategy", "NONE") or "NONE"

        if not p_config:
            log.warning(f"补号任务分发失败：平台 {platform} 不存在或未启用")
            return

        # 随机选取未使用的邮箱
        rows = (
            await db.execute(
                select(EmailAsset)
                .where(
                    EmailAsset.status == EmailAssetStatus.AVAILABLE,
                    EmailAsset.platform_key.is_(None) | (EmailAsset.platform_key == platform),
                )
                .order_by(EmailAsset.assigned_at.asc().nullsfirst())
                .limit(batch_size)
            )
        ).scalars().all()

        if not rows:
            log.warning(f"补号任务分发失败：无可用邮箱资源 (platform={platform})")
            return

        fernet = settings.encryption.fernet

        for email_asset in rows:
            # 解密邮箱密码
            email_password = email_asset.decrypt_password(fernet)

            # 创建任务记录（关联 email_asset_id，标记为自动补号）
            task = TaskLog(
                platform_id=platform_id,
                email_asset_id=email_asset.id,  # Task 4: 关联邮箱资产
                status=TaskStatus.PENDING.value,
                source="auto_replenish",  # 区分普通注册任务 vs 补号任务
            )
            db.add(task)
            await db.flush()
            await db.refresh(task)

            # 标记邮箱已分配
            email_asset.status = EmailAssetStatus.ASSIGNED
            email_asset.assigned_at = datetime.now(UTC)

            # 入队（传递所有 Task 1 / Task 4 参数）
            await queue_service.enqueue_register_task(
                task_id=task.id,
                platform=platform,
                email=email_asset.email,
                email_password=email_password,
                email_asset_id=email_asset.id,  # Task 4
                proxy_url=email_asset.proxy_url or "",
                master_api_url="http://master:8000",
                api_key=settings.api_key,
                replenish=True,
                # Task 1: 平台配置参数
                platform_key=platform,
                mail_sender=mail_sender,
                mail_keyword=mail_keyword,
                promo_code=promo_code,
                upgrade_strategy=upgrade_strategy,
            )

        await db.commit()
        log.info(f"已分发 {len(rows)} 个补号任务: platform={platform}")
