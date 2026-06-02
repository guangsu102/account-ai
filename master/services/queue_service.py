"""任务队列服务 (Producer).

提供统一的异步任务入队接口，支持 Cursor 和 Windsurf 双平台。
任务通过 Redis 写入队列，由独立 Worker 进程消费并启动容器。

接口约定：
- `enqueue_*_or_raise(...)`：对外唯一主入口，失败即抛异常
- 同一 `task_id` 仅允许入队一次（通过 Redis 幂等键保证）
"""

from __future__ import annotations

import json
from enum import Enum
from typing import TYPE_CHECKING

from cryptography.fernet import Fernet
from arq.connections import RedisSettings

from master.core.config import settings
from master.core.logging import log

if TYPE_CHECKING:
    from redis.asyncio import Redis


# =============================================================================
# 任务类型枚举
# =============================================================================


class TaskType(str, Enum):
    """任务类型枚举."""

    REGISTER = "REGISTER"
    REFRESH_TOKEN = "REFRESH_TOKEN"


class TaskStatus(str, Enum):
    """任务执行状态枚举（与 TaskLog 模型保持一致）."""

    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


# =============================================================================
# 任务负载数据结构
# =============================================================================


class TaskJobPayload:
    """任务负载数据结构.

    作为 dict 被序列化为 JSON 写入 Arq 任务队列。
    所有字段必须可 JSON 序列化。

    Attributes:
        task_id: 数据库 TaskLog 记录 ID
        task_type: REGISTER | REFRESH_TOKEN
        platform: cursor | windsurf
        email: 注册邮箱
        email_password: 邮箱密码（用于 IMAP 读取验证码）
        password: 平台账号密码（可选，REFRESH_TOKEN 时可能用到）
        proxy_url: HTTP/SOCKS5 代理 URL（可选）
        captcha_api_key: 打码平台 API Key
        captcha_provider: 打码平台名称
        webhook_url: 完成后回调地址（可选）
        master_api_url: Master API 地址（Worker 回调用）
        api_key: Master API 访问密钥（Worker 回调用）
        machine_id: Cursor 设备标识（仅 cursor，REFRESH_TOKEN 时可复用）
        replenish: 是否为自动补号任务
    """

    __slots__ = (
        "task_id",
        "task_type",
        "platform",
        "email",
        "email_password",
        "password",
        "proxy_url",
        "captcha_api_key",
        "captcha_provider",
        "webhook_url",
        "master_api_url",
        "api_key",
        "machine_id",
        "replenish",
        # ── Task 4: 资产关联 ──────────────────────────
        "email_asset_id",
        # ── Task 1: 平台配置参数 ─────────────────────
        "platform_key",
        "mail_sender",
        "mail_keyword",
        "promo_code",
        "upgrade_strategy",
        # ── 信用卡信息 (REQUIRE_CARD 策略时传递) ─────────
        "credit_card_info",
        "credit_card_id",
        "task_secret",
    )

    def __init__(
        self,
        task_id: int,
        task_type: TaskType,
        platform: str,
        email: str,
        email_password: str,
        *,
        password: str = "",
        proxy_url: str = "",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        webhook_url: str = "",
        master_api_url: str = "http://host.docker.internal:8000",
        api_key: str = "",
        machine_id: str = "",
        replenish: bool = False,
        # ── Task 4: 资产关联 ──────────────────────────
        email_asset_id: int = 0,
        # ── Task 1: 平台配置参数 ─────────────────────
        platform_key: str = "",
        mail_sender: str = "",
        mail_keyword: str = "",
        promo_code: str = "",
        upgrade_strategy: str = "NONE",
        # ── 信用卡信息 ───────────────────────────────
        credit_card_info: dict | None = None,
        credit_card_id: int = 0,  # 关联的 CreditCard 表主键（回调时使用）
        task_secret: str = "",
    ) -> None:
        self.task_id = task_id
        self.task_type = task_type
        self.platform = platform
        self.email = email
        self.email_password = email_password
        self.password = password
        self.proxy_url = proxy_url
        self.captcha_api_key = captcha_api_key
        self.captcha_provider = captcha_provider
        self.webhook_url = webhook_url
        self.master_api_url = master_api_url
        self.api_key = api_key
        self.machine_id = machine_id
        self.replenish = replenish
        # Task 4
        self.email_asset_id = email_asset_id
        # Task 1
        self.platform_key = platform_key
        self.mail_sender = mail_sender
        self.mail_keyword = mail_keyword
        self.promo_code = promo_code
        self.upgrade_strategy = upgrade_strategy
        # 信用卡
        self.credit_card_info = credit_card_info
        self.credit_card_id = credit_card_id
        self.task_secret = task_secret

    def to_dict(self) -> dict:
        """序列化为字典（写入 Redis 时 JSON 编码）."""
        return {
            "task_id": self.task_id,
            "task_type": self.task_type.value,
            "platform": self.platform,
            "email": self.email,
            "email_password": self._encrypt_sensitive_value(self.email_password),
            "password": self._encrypt_sensitive_value(self.password),
            "proxy_url": self.proxy_url,
            "captcha_api_key": self._encrypt_sensitive_value(self.captcha_api_key),
            "captcha_provider": self.captcha_provider,
            "webhook_url": self.webhook_url,
            "master_api_url": self.master_api_url,
            "api_key": self._encrypt_sensitive_value(self.api_key),
            "machine_id": self.machine_id,
            "replenish": self.replenish,
            # Task 4
            "email_asset_id": self.email_asset_id,
            # Task 1
            "platform_key": self.platform_key,
            "mail_sender": self.mail_sender,
            "mail_keyword": self.mail_keyword,
            "promo_code": self.promo_code,
            "upgrade_strategy": self.upgrade_strategy,
            # 信用卡
            "credit_card_info": self.credit_card_info,
            "credit_card_id": self.credit_card_id,
            "task_secret": self.task_secret,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TaskJobPayload":
        """从字典反序列化."""
        return cls(
            task_id=data["task_id"],
            task_type=TaskType(data["task_type"]),
            platform=data["platform"],
            email=data["email"],
            email_password=data["email_password"],
            password=data.get("password", ""),
            proxy_url=data.get("proxy_url", ""),
            captcha_api_key=data.get("captcha_api_key", ""),
            captcha_provider=data.get("captcha_provider", "2captcha"),
            webhook_url=data.get("webhook_url", ""),
            master_api_url=data.get("master_api_url", "http://host.docker.internal:8000"),
            api_key=data.get("api_key", ""),
            machine_id=data.get("machine_id", ""),
            replenish=data.get("replenish", False),
            # Task 4
            email_asset_id=data.get("email_asset_id", 0),
            # Task 1
            platform_key=data.get("platform_key", ""),
            mail_sender=data.get("mail_sender", ""),
            mail_keyword=data.get("mail_keyword", ""),
            promo_code=data.get("promo_code", ""),
            upgrade_strategy=data.get("upgrade_strategy", "NONE"),
            # 信用卡
            credit_card_info=data.get("credit_card_info"),
            credit_card_id=data.get("credit_card_id", 0),
            task_secret=data.get("task_secret", ""),
        )


# =============================================================================
# 任务队列服务
# =============================================================================


class TaskQueueError(RuntimeError):
    """任务入队失败。"""


class TaskAlreadyQueuedError(TaskQueueError):
    """任务已入队（幂等冲突）。"""


class TaskQueueService:
    """任务队列服务（Producer）.

    封装 Arq 的任务入队逻辑，提供平台无关的任务提交接口。
    不直接操作 Docker，仅将任务写入 Redis 队列。

    Usage:
        service = TaskQueueService(redis_client)
        await service.enqueue_register_task(
            task_id=123,
            platform="cursor",
            email="xxx@xxx.com",
            email_password="xxxx",
            proxy_url="http://ip:port",
        )
    """

    QUEUE_NAME = "master:register_queue"

    def __init__(self, redis_client: "Redis") -> None:
        """初始化队列服务.

        Args:
            redis_client: 异步 Redis 客户端
        """
        self._redis = redis_client

    @staticmethod
    def _encrypt_sensitive_value(value: str) -> str:
        """使用应用级 Fernet 加密敏感字符串."""
        if not value:
            return ""
        return settings.encryption.fernet.encrypt(value.encode()).decode()

    @staticmethod
    def _decrypt_sensitive_value(value: str) -> str:
        """解密敏感字符串（保留给 Worker 侧使用时可复用）."""
        if not value:
            return ""
        return settings.encryption.fernet.decrypt(value.encode()).decode()
    async def _is_already_queued(self, task_id: int) -> bool:
        """检查任务是否已在队列中（幂等保护）.

        使用 Redis SET NX 原子操作，防止同一任务重复入队。

        Args:
            task_id: 数据库任务 ID

        Returns:
            bool: True 表示已在队列中
        """
        key = f"task:queued:{task_id}"
        # setnx 返回 True 表示 key 不存在（新入队），False 表示已存在
        is_new = await self._redis.set(key, "1", nx=True, ex=3600)
        if is_new:
            return False
        return True

    async def enqueue_register_task_or_raise(
        self,
        task_id: int,
        platform: str,
        email: str,
        email_password: str,
        *,
        password: str = "",
        proxy_url: str = "",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        webhook_url: str = "",
        master_api_url: str = "http://host.docker.internal:8000",
        api_key: str = "",
        machine_id: str = "",
        replenish: bool = False,
        # ── Task 4: 资产关联 ──────────────────────────
        email_asset_id: int = 0,
        # ── Task 1: 平台配置参数 ────────────────────
        platform_key: str = "",
        mail_sender: str = "",
        mail_keyword: str = "",
        promo_code: str = "",
        upgrade_strategy: str = "NONE",
        # ── 信用卡信息 (REQUIRE_CARD 策略时传递) ───────
        credit_card_info: dict | None = None,
        credit_card_id: int = 0,
        # ── 任务密钥 (用于 Worker 拉取敏感凭据) ─────────
        task_secret: str = "",
    ) -> None:
        """入队一个注册任务.

        Args:
            task_id: 数据库 TaskLog 记录 ID
            platform: 平台标识 (cursor | windsurf)
            email: 注册邮箱
            email_password: 邮箱密码
            password: 平台账号密码（可选）
            proxy_url: HTTP/SOCKS5 代理 URL
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称
            webhook_url: 完成后回调地址
            master_api_url: Master API 地址
            api_key: Master API 密钥
            machine_id: Cursor 设备标识（仅 cursor）
            replenish: 是否为自动补号任务
            email_asset_id: 关联的 EmailAsset 表主键 (Task 4)
            platform_key: 平台标识 (Task 1)
            mail_sender: 验证码邮件发件人过滤 (Task 1)
            mail_keyword: 验证码邮件关键词 (Task 1)
            promo_code: 邀请码 (Task 1)
            upgrade_strategy: 权益获取策略 (Task 1)
            credit_card_info: 信用卡明文信息 (REQUIRE_CARD 策略时)

        Raises:
            TaskAlreadyQueuedError: 任务已存在于队列中
            TaskQueueError: Redis 写入失败或其他入队异常
        """
        if await self._is_already_queued(task_id):
            log.warning(f"任务 {task_id} 已在队列中，跳过重复入队")
            raise TaskAlreadyQueuedError(f"task {task_id} already queued")

        payload = TaskJobPayload(
            task_id=task_id,
            task_type=TaskType.REGISTER,
            platform=platform,
            email=email,
            email_password=email_password,
            password=password,
            proxy_url=proxy_url,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            webhook_url=webhook_url,
            master_api_url=master_api_url,
            api_key=api_key,
            machine_id=machine_id,
            replenish=replenish,
            # Task 4
            email_asset_id=email_asset_id,
            # Task 1
            platform_key=platform_key,
            mail_sender=mail_sender,
            mail_keyword=mail_keyword,
            promo_code=promo_code,
            upgrade_strategy=upgrade_strategy,
            # 信用卡
            credit_card_info=credit_card_info,
            credit_card_id=credit_card_id,
            # 任务密钥
            task_secret=task_secret,
        )

        job_data = payload.to_dict()
        queue_key = f"task:queued:{task_id}"

        try:
            await self._redis.rpush(
                self.QUEUE_NAME,
                json.dumps(job_data),
            )
            # 仅在队列写入成功后再写幂等标记，避免留下“已标记但未入队”的脏状态
            await self._redis.set(queue_key, "1", ex=3600)
        except Exception as exc:
            # 入队失败时清理幂等标记，允许后续重试
            await self._redis.delete(queue_key)
            raise TaskQueueError(f"failed to enqueue task {task_id}") from exc

        log.info(
            f"任务入队成功: task_id={task_id} platform={platform} "
            f"email={email} replenish={replenish} card={'Yes' if credit_card_info else 'No'}"
        )

    async def enqueue_refresh_token_task_or_raise(
        self,
        task_id: int,
        platform: str,
        email: str,
        email_password: str = "",
        *,
        password: str = "",
        proxy_url: str = "",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        master_api_url: str = "http://host.docker.internal:8000",
        api_key: str = "",
        machine_id: str = "",
    ) -> None:
        """入队一个 Token 刷新任务.

        Args:
            task_id: 账号 ID（作为任务标识）
            platform: 平台标识 (cursor)
            email: 账号邮箱
            email_password: 邮箱密码
            password: 账号密码
            proxy_url: 代理 URL
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称
            master_api_url: Master API 地址
            api_key: Master API 密钥
            machine_id: 已有的 machine_id

        Raises:
            TaskAlreadyQueuedError: 任务已存在于队列中
            TaskQueueError: Redis 写入失败或其他入队异常
        """
        if await self._is_already_queued(task_id):
            log.warning(f"Token 刷新任务 {task_id} 已在队列中，跳过")
            raise TaskAlreadyQueuedError(f"task {task_id} already queued")

        payload = TaskJobPayload(
            task_id=task_id,
            task_type=TaskType.REFRESH_TOKEN,
            platform=platform,
            email=email,
            email_password=email_password,
            password=password,
            proxy_url=proxy_url,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            master_api_url=master_api_url,
            api_key=api_key,
            machine_id=machine_id,
        )

        try:
            await self._redis.rpush(self.QUEUE_NAME, json.dumps(payload.to_dict()))
        except Exception as exc:
            raise TaskQueueError(f"failed to enqueue token refresh task {task_id}") from exc
        log.info(f"Token 刷新任务入队成功: task_id={task_id} platform={platform}")

    async def get_queue_stats(self) -> dict:
        """获取队列统计信息.

        Returns:
            dict: 包含队列长度、等待任务数等信息
        """
        queue_len = await self._redis.llen(self.QUEUE_NAME)

        # 扫描所有已入队的 task_id
        keys = await self._redis.keys("task:queued:*")
        queued_task_ids = [int(k.decode().split(":")[-1]) for k in keys]

        return {
            "queue_name": self.QUEUE_NAME,
            "queue_length": queue_len,
            "queued_task_count": len(queued_task_ids),
            "queued_task_ids": queued_task_ids[:100],  # 限制返回数量
        }


# =============================================================================
# Arq Redis 连接配置（供 Worker 入口使用）
# =============================================================================


def create_arq_redis_settings() -> RedisSettings:
    """创建 Arq 所需的 Redis 连接配置.

    Returns:
        RedisSettings: 传入 arq.Worker() 的 Redis 连接参数
    """
    return RedisSettings(
        host=settings.redis.host,
        port=settings.redis.port,
        database=settings.redis.db,
        password=settings.redis.password or None,
    )