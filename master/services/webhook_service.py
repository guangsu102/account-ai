"""Webhook 回调服务.

任务成功/失败后发送 Webhook 通知，支持重试机制。

重试策略：
- 最大重试次数：3 次
- 重试间隔：60 秒
- 失败记录：写入 webhook_logs 表
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx
from loguru import logger as log

if TYPE_CHECKING:
    import redis.asyncio as redis
    from sqlalchemy.ext.asyncio import AsyncSession


# =============================================================================
# 常量
# =============================================================================

MAX_WEBHOOK_RETRIES = 3
WEBHOOK_RETRY_DELAY_SECONDS = 60
WEBHOOK_TIMEOUT_SECONDS = 30
WEBHOOK_QUEUE_KEY = "master:webhook:pending"
WEBHOOK_PROCESSING_KEY = "master:webhook:processing"


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class WebhookPayload:
    """Webhook 负载数据结构."""

    task_id: int
    platform: str
    status: str
    email: str | None = None
    error_message: str | None = None
    account_id: int | None = None
    retry_count: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        """转换为字典."""
        return {
            "task_id": self.task_id,
            "platform": self.platform,
            "status": self.status,
            "email": self.email,
            "error_message": self.error_message,
            "account_id": self.account_id,
            "retry_count": self.retry_count,
            "timestamp": self.timestamp,
        }

    def to_json(self) -> str:
        """转换为 JSON 字符串."""
        return json.dumps(self.to_dict(), ensure_ascii=False)


@dataclass
class WebhookResult:
    """Webhook 发送结果."""

    success: bool
    task_id: int
    webhook_url: str
    status_code: int | None = None
    error_message: str | None = None
    retry_count: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


# =============================================================================
# Webhook 服务
# =============================================================================


class WebhookService:
    """Webhook 回调服务.

    功能：
    - 发送 Webhook 通知
    - 重试失败请求
    - 记录发送历史

    Usage:
        service = WebhookService(db, redis_client)
        await service.send_webhook(
            webhook_url="https://example.com/webhook",
            payload=WebhookPayload(task_id=1, platform="cursor", status="SUCCESS"),
        )
    """

    def __init__(
        self,
        session: "AsyncSession",
        redis_client: "redis.Redis",
        timeout: float = WEBHOOK_TIMEOUT_SECONDS,
    ) -> None:
        self._session = session
        self._redis = redis_client
        self._timeout = timeout

    async def send_webhook(
        self,
        webhook_url: str,
        payload: WebhookPayload,
        secret: str | None = None,
    ) -> WebhookResult:
        """发送 Webhook 通知.

        Args:
            webhook_url: Webhook URL
            payload: 负载数据
            secret: 可选的签名密钥

        Returns:
            WebhookResult: 发送结果
        """
        if not webhook_url:
            log.debug(f"[Webhook] task_id={payload.task_id} 无 Webhook URL，跳过")
            return WebhookResult(
                success=True,
                task_id=payload.task_id,
                webhook_url="",
            )

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Cursor-Account-Webhook/1.0",
        }

        body = payload.to_json()

        # 添加签名
        if secret:
            signature = hmac.new(
                secret.encode(),
                body.encode(),
                hashlib.sha256,
            ).hexdigest()
            headers["X-Webhook-Signature"] = f"sha256={signature}"

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    webhook_url,
                    content=body,
                    headers=headers,
                )

                if response.status_code >= 200 and response.status_code < 300:
                    log.info(
                        f"[Webhook] task_id={payload.task_id} 发送成功 "
                        f"status={response.status_code}"
                    )
                    return WebhookResult(
                        success=True,
                        task_id=payload.task_id,
                        webhook_url=webhook_url,
                        status_code=response.status_code,
                    )
                else:
                    log.warning(
                        f"[Webhook] task_id={payload.task_id} 发送失败 "
                        f"status={response.status_code} response={response.text[:200]}"
                    )
                    return WebhookResult(
                        success=False,
                        task_id=payload.task_id,
                        webhook_url=webhook_url,
                        status_code=response.status_code,
                        error_message=response.text[:500],
                    )

        except httpx.TimeoutException:
            log.warning(f"[Webhook] task_id={payload.task_id} 超时")
            return WebhookResult(
                success=False,
                task_id=payload.task_id,
                webhook_url=webhook_url,
                error_message="Timeout",
            )
        except Exception as e:
            log.error(f"[Webhook] task_id={payload.task_id} 异常: {e}")
            return WebhookResult(
                success=False,
                task_id=payload.task_id,
                webhook_url=webhook_url,
                error_message=str(e),
            )

    async def send_with_retry(
        self,
        webhook_url: str,
        payload: WebhookPayload,
        secret: str | None = None,
    ) -> WebhookResult:
        """发送 Webhook 并支持重试.

        失败后自动加入重试队列，由后台调度器处理。

        Args:
            webhook_url: Webhook URL
            payload: 负载数据
            secret: 可选的签名密钥

        Returns:
            WebhookResult: 发送结果
        """
        result = await self.send_webhook(webhook_url, payload, secret)

        if result.success:
            # 记录成功日志
            await self._log_webhook_result(result, payload)
            return result

        # 加入重试队列
        if payload.retry_count < MAX_WEBHOOK_RETRIES:
            await self._enqueue_retry(webhook_url, payload, secret)
        else:
            log.warning(
                f"[Webhook] task_id={payload.task_id} 超过最大重试次数 "
                f"{MAX_WEBHOOK_RETRIES}，放弃"
            )
            await self._log_webhook_result(result, payload)

        return result

    async def _enqueue_retry(
        self,
        webhook_url: str,
        payload: WebhookPayload,
        secret: str | None = None,
    ) -> None:
        """将失败的 Webhook 加入重试队列.

        Args:
            webhook_url: Webhook URL
            payload: 负载数据
            secret: 可选的签名密钥
        """
        retry_data = {
            "webhook_url": webhook_url,
            "payload": payload.to_dict(),
            "secret": secret,
            "retry_count": payload.retry_count + 1,
            "scheduled_at": datetime.now(UTC).isoformat(),
            "next_retry_at": (
                datetime.now(UTC) + timedelta(seconds=WEBHOOK_RETRY_DELAY_SECONDS)
            ).isoformat(),
        }

        await self._redis.rpush(
            WEBHOOK_QUEUE_KEY,
            json.dumps(retry_data, ensure_ascii=False),
        )

        log.info(
            f"[Webhook] task_id={payload.task_id} 已加入重试队列 "
            f"(retry_count={payload.retry_count + 1}/{MAX_WEBHOOK_RETRIES})"
        )

    async def _log_webhook_result(
        self,
        result: WebhookResult,
        payload: WebhookPayload,
    ) -> None:
        """记录 Webhook 发送结果到数据库.

        Args:
            result: 发送结果
            payload: 负载数据
        """
        try:
            from master.models.webhook_log import WebhookLog

            log_entry = WebhookLog(
                task_id=payload.task_id,
                webhook_url=result.webhook_url,
                status_code=result.status_code,
                success=result.success,
                error_message=result.error_message,
                retry_count=result.retry_count,
            )
            self._session.add(log_entry)
            await self._session.flush()

        except Exception as e:
            log.warning(f"[Webhook] 记录日志失败: {e}")

    async def process_retry_queue(self) -> int:
        """处理重试队列中的 Webhook.

        Returns:
            成功发送的数量
        """
        processed = 0
        success_count = 0

        while True:
            task_data = await self._redis.lpop(WEBHOOK_QUEUE_KEY)
            if not task_data:
                break

            processed += 1

            try:
                data = json.loads(task_data)
                webhook_url = data["webhook_url"]
                payload_dict = data["payload"]
                secret = data.get("secret")
                retry_count = data["retry_count"]

                # 检查是否到达重试时间
                next_retry_at = data.get("next_retry_at")
                if next_retry_at:
                    next_retry_time = datetime.fromisoformat(
                        next_retry_at.replace("Z", "+00:00")
                    )
                    if datetime.now(UTC) < next_retry_time:
                        # 未到重试时间，放回队列头部
                        await self._redis.lpush(WEBHOOK_QUEUE_KEY, task_data)
                        continue

                payload = WebhookPayload(
                    task_id=payload_dict["task_id"],
                    platform=payload_dict["platform"],
                    status=payload_dict["status"],
                    email=payload_dict.get("email"),
                    error_message=payload_dict.get("error_message"),
                    account_id=payload_dict.get("account_id"),
                    retry_count=retry_count,
                )

                result = await self.send_webhook(webhook_url, payload, secret)

                if result.success:
                    success_count += 1
                    await self._log_webhook_result(result, payload)
                elif retry_count < MAX_WEBHOOK_RETRIES:
                    # 继续重试
                    await self._enqueue_retry(webhook_url, payload, secret)
                else:
                    # 超过重试上限，记录失败
                    await self._log_webhook_result(result, payload)

            except Exception as e:
                log.error(f"[Webhook] 处理重试任务失败: {e}")

        if processed > 0:
            log.info(
                f"[Webhook] 处理重试队列完成: processed={processed}, "
                f"success={success_count}"
            )

        return success_count


# =============================================================================
# 便捷函数
# =============================================================================


async def notify_task_webhook(
    session: "AsyncSession",
    redis_client: "redis.Redis",
    webhook_url: str,
    task_id: int,
    platform: str,
    status: str,
    email: str | None = None,
    error_message: str | None = None,
    account_id: int | None = None,
    secret: str | None = None,
) -> WebhookResult:
    """发送任务状态 Webhook 通知的便捷函数.

    Args:
        session: 数据库会话
        redis_client: Redis 客户端
        webhook_url: Webhook URL
        task_id: 任务 ID
        platform: 平台标识
        status: 任务状态
        email: 邮箱地址
        error_message: 错误信息
        account_id: 账号 ID
        secret: 签名密钥

    Returns:
        WebhookResult: 发送结果
    """
    if not webhook_url:
        return WebhookResult(
            success=True,
            task_id=task_id,
            webhook_url="",
        )

    service = WebhookService(session, redis_client)
    payload = WebhookPayload(
        task_id=task_id,
        platform=platform,
        status=status,
        email=email,
        error_message=error_message,
        account_id=account_id,
    )

    return await service.send_with_retry(webhook_url, payload, secret)