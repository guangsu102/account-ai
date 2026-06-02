"""任务创建补偿工具.

用于在任务创建、资产分配或入队失败时统一回滚数据库状态，避免散落在 API 层中的重复补偿逻辑。
"""

from __future__ import annotations

from loguru import logger as log

from master.core.database import AsyncSession
from master.models import EmailAsset, TaskLog
from master.models.enums import EmailAssetStatus


async def rollback_task_creation(
    db: AsyncSession,
    task: TaskLog,
    email_asset: EmailAsset,
    reason: str,
) -> None:
    """统一回滚任务创建与邮箱资产状态.

    Args:
        db: 数据库会话
        task: 待回滚的任务记录
        email_asset: 需要恢复的邮箱资产
        reason: 回滚原因，用于日志追踪
    """
    await db.delete(task)
    email_asset.status = EmailAssetStatus.AVAILABLE
    email_asset.assigned_at = None
    log.warning(f"任务创建失败: email={email_asset.email} reason={reason}")
