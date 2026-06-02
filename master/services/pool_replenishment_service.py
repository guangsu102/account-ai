"""账号池补充 REST API 服务层 (PoolReplenishmentService).

Phase 9: 自动账号池补充

提供手动触发补号和补号历史查询接口的服务层。
被 pool_config.py API 路由调用。

Usage:
    svc = PoolReplenishmentService(db)
    result = await svc.force_trigger(platform_id)
    history = await svc.get_replenish_history(platform_id, limit=20)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.core.logging import log
from master.models.platform_config import PlatformConfig
from master.models.task_log import TaskLog


@dataclass
class ForceTriggerResult:
    """手动触发补号结果."""

    platform_id: int
    platform_key: str
    dispatched: int
    reason: str
    note: str | None = None


@dataclass
class ReplenishHistoryItem:
    """补号历史记录项."""

    task_id: int
    status: str
    source: str
    created_at: datetime
    finished_at: datetime | None
    email_asset_id: int | None
    account_id: int | None
    error_message: str | None


class PoolReplenishmentService:
    """账号池补充服务层.

    提供手动触发补号（绕过冷却期和 min_size 检查）、
    补号历史查询等接口。

    与 PoolReplenishmentScheduler 的区别：
    - Scheduler：由 APScheduler 定时驱动，自动补充
    - Service：手动触发接口，支持强制补号和历史查询
    """

    def __init__(self, session: AsyncSession) -> None:
        """初始化服务层.

        Args:
            session: 异步数据库会话
        """
        self._db = session

    async def force_trigger(self, platform_id: int) -> ForceTriggerResult:
        """强制触发一次补号任务（绕过冷却期和 min_size 检查）。

        仍受 pool_max_size 上限约束。

        Args:
            platform_id: 平台 ID

        Returns:
            ForceTriggerResult: 触发结果

        Raises:
            ValueError: 平台不存在或未启用
        """
        from master.core.redis_pool import pool as redis_pool
        from master.models.email_asset import EmailAsset
        from master.models.enums import EmailAssetStatus
        from master.services.pool_size_service import PoolSizeService

        # 查找平台配置
        platform = await self._db.get(PlatformConfig, platform_id)
        if not platform:
            raise ValueError(f"Platform {platform_id} not found")

        if not platform.pool_enabled:
            raise ValueError(f"Platform {platform_id} not enabled for pool replenishment")

        # 查询当前池大小
        pool_service = PoolSizeService(self._db)
        pool_size = await pool_service.get_available_count(platform.platform_key)

        # 检查是否已达上限
        remaining = max(0, platform.pool_max_size - pool_size)
        if remaining <= 0:
            log.warning(
                f"[PoolReplenishmentService] Max pool size reached: "
                f"platform={platform.platform_key} current={pool_size} max={platform.pool_max_size}"
            )
            return ForceTriggerResult(
                platform_id=platform_id,
                platform_key=platform.platform_key,
                dispatched=0,
                reason="max_size_reached",
                note=f"池已满: {pool_size}/{platform.pool_max_size}",
            )

        batch_size = min(platform.pool_batch_size, remaining)

        # 随机选取 AVAILABLE 邮箱
        rows = (
            await self._db.execute(
                select(EmailAsset)
                .where(
                    EmailAsset.status == EmailAssetStatus.AVAILABLE,
                    (EmailAsset.platform_key.is_(None)) | (EmailAsset.platform_key == platform.platform_key),
                )
                .order_by(EmailAsset.assigned_at.asc().nullsfirst())
                .limit(batch_size)
            )
        ).scalars().all()

        if not rows:
            log.warning(
                f"[PoolReplenishmentService] No available email assets: "
                f"platform={platform.platform_key}"
            )
            return ForceTriggerResult(
                platform_id=platform_id,
                platform_key=platform.platform_key,
                dispatched=0,
                reason="no_email_assets",
                note="无可用邮箱资源",
            )

        fernet = settings.encryption.fernet
        dispatched = 0

        # 获取 Redis 客户端
        async with redis_pool.get() as redis_client:
            mail_sender = getattr(platform, "mail_sender", "") or ""
            mail_keyword = getattr(platform, "mail_keyword", "") or ""
            promo_code = getattr(platform, "promo_code", "") or ""
            upgrade_strategy = getattr(platform, "upgrade_strategy", "NONE") or "NONE"

            import json

            for email_asset in rows:
                email_password = email_asset.decrypt_password(fernet)

                # 创建任务记录（标记为手动触发）
                task = TaskLog(
                    platform_id=platform.id,
                    email_asset_id=email_asset.id,
                    status="PENDING",
                    source="manual",
                )
                self._db.add(task)
                await self._db.flush()
                await self._db.refresh(task)

                # 标记邮箱已分配
                email_asset.status = EmailAssetStatus.ASSIGNED
                email_asset.assigned_at = datetime.now(UTC)

                # 写入 Redis 队列
                job_data = {
                    "task_id": task.id,
                    "task_type": "REGISTER",
                    "platform": platform.platform_key,
                    "email": email_asset.email,
                    "email_password": email_password,
                    "email_asset_id": email_asset.id,
                    "proxy_url": email_asset.proxy_url or "",
                    "master_api_url": f"http://{settings.api_host}:{settings.api_port}",
                    "api_key": settings.api_key,
                    "replenish": False,  # 手动触发不走补号逻辑
                    "platform_key": platform.platform_key,
                    "mail_sender": mail_sender,
                    "mail_keyword": mail_keyword,
                    "promo_code": promo_code,
                    "upgrade_strategy": upgrade_strategy,
                }

                await redis_client.rpush("master:register_queue", json.dumps(job_data))
                dispatched += 1

            # 更新 last_replenishment_at
            platform.last_replenishment_at = datetime.now(UTC)

            await self._db.commit()

            log.info(
                f"[PoolReplenishmentService] Force trigger: "
                f"platform={platform.platform_key} dispatched={dispatched}"
            )

            return ForceTriggerResult(
                platform_id=platform_id,
                platform_key=platform.platform_key,
                dispatched=dispatched,
                reason="manual_trigger",
                note=f"已分发 {dispatched} 个任务",
            )

    async def get_replenish_history(
        self,
        platform_id: int,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ReplenishHistoryItem], int]:
        """查询补号历史记录（仅 source='auto_replenish'）。

        Args:
            platform_id: 平台 ID
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            (items, total): 历史记录列表和总数
        """
        # 查询总数
        count_q = (
            select(func.count(TaskLog.id))
            .where(
                TaskLog.platform_id == platform_id,
                TaskLog.source == "auto_replenish",
            )
        )
        total = (await self._db.execute(count_q)).scalar() or 0

        # 查询记录
        rows_q = (
            select(TaskLog)
            .where(
                TaskLog.platform_id == platform_id,
                TaskLog.source == "auto_replenish",
            )
            .order_by(TaskLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._db.execute(rows_q)).scalars().all()

        items = [
            ReplenishHistoryItem(
                task_id=r.id,
                status=r.status,
                source=r.source or "unknown",
                created_at=r.created_at,
                finished_at=r.finished_at,
                email_asset_id=r.email_asset_id,
                account_id=r.account_id,
                error_message=r.error_message,
            )
            for r in rows
        ]

        return items, total
