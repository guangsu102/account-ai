"""账号池健康分快照调度器 (PoolHealthSnapshotScheduler).

Phase 10: 测试与部署验收 / Dashboard 趋势图真实数据

核心职责：
  - 每小时执行一次，从 cursor_account_pools / windsurf_account_pools
    聚合当前健康分、账号数量等指标，写入 pool_health_snapshots 表
  - Dashboard 趋势图查询近 N 天快照，绘制真实账号池健康分曲线

快照频率：每小时（0, 1, 2, ..., 23 时各一次）
数据保留：默认保留 30 天，由后台任务清理

依赖：
  - PoolHealthSnapshot 模型
  - APScheduler（通过 FastAPI lifespan 启动/停止）
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from master.core.database import async_session_maker
from master.core.logging import log
from master.models.cursor_account_pool import CursorAccountPool
from master.models.pool_health_snapshot import PoolHealthSnapshot
from master.models.windsurf_account_pool import WindsurfAccountPool

# =============================================================================
# 常量
# =============================================================================

BJ_TZ = ZoneInfo("Asia/Shanghai")


# =============================================================================
# 核心：执行快照
# =============================================================================


async def run_snapshot() -> dict:
    """从账号池表聚合当前健康分，写入快照表。

    Returns:
        快照写入结果统计
    """
    bj_now = datetime.now(BJ_TZ)
    snapshot_date = bj_now.replace(hour=0, minute=0, second=0, microsecond=0)
    snapshot_hour = bj_now.hour

    results = {}

    async with async_session_maker() as session:
        # ── Cursor 快照 ───────────────────────────────────────────────────
        cursor_result = await session.execute(
            select(
                func.count(CursorAccountPool.id).label("account_count"),
                func.avg(CursorAccountPool.health_score).label("avg_score"),
                func.sum(CursorAccountPool.credit_remaining).label("total_credit"),
            )
            .where(CursorAccountPool.health_score > 0)
        )
        cursor_row = cursor_result.one()
        account_count = cursor_row.account_count or 0
        avg_score = round(cursor_row.avg_score or 0, 2)
        total_credit = int(cursor_row.total_credit or 0)

        await session.execute(
            pg_insert(PoolHealthSnapshot)
            .values(
                platform_key="cursor",
                snapshot_date=snapshot_date,
                snapshot_hour=snapshot_hour,
                account_count=account_count,
                healthy_count=account_count,
                avg_health_score=avg_score,
                total_credit_remaining=total_credit,
            )
            .on_conflict_do_update(
                index_elements=["platform_key", "snapshot_date"],
                set_={
                    "snapshot_hour": snapshot_hour,
                    "account_count": account_count,
                    "healthy_count": account_count,
                    "avg_health_score": avg_score,
                    "total_credit_remaining": total_credit,
                },
            )
        )

        results["cursor"] = {
            "account_count": account_count,
            "avg_health_score": avg_score,
            "total_credit": total_credit,
        }

        # ── Windsurf 快照 ─────────────────────────────────────────────────
        windsurf_result = await session.execute(
            select(
                func.count(WindsurfAccountPool.id).label("account_count"),
                func.avg(WindsurfAccountPool.health_score).label("avg_score"),
            )
            .where(WindsurfAccountPool.health_score > 0)
        )
        windsurf_row = windsurf_result.one()
        ws_account_count = windsurf_row.account_count or 0
        ws_avg_score = round(windsurf_row.avg_score or 0, 2)

        await session.execute(
            pg_insert(PoolHealthSnapshot)
            .values(
                platform_key="windsurf",
                snapshot_date=snapshot_date,
                snapshot_hour=snapshot_hour,
                account_count=ws_account_count,
                healthy_count=ws_account_count,
                avg_health_score=ws_avg_score,
                total_credit_remaining=0,
            )
            .on_conflict_do_update(
                index_elements=["platform_key", "snapshot_date"],
                set_={
                    "snapshot_hour": snapshot_hour,
                    "account_count": ws_account_count,
                    "healthy_count": ws_account_count,
                    "avg_health_score": ws_avg_score,
                },
            )
        )

        results["windsurf"] = {
            "account_count": ws_account_count,
            "avg_health_score": ws_avg_score,
        }

        await session.commit()

    log.info(
        f"[PoolHealthSnapshot] {bj_now.isoformat()} "
        f"cursor_avg={avg_score} windsurf_avg={ws_avg_score}"
    )
    return results


# =============================================================================
# APScheduler 调度器
# =============================================================================

_scheduler: AsyncIOScheduler | None = None


def start_scheduler() -> None:
    """在 FastAPI lifespan 启动阶段调用."""
    global _scheduler
    if _scheduler is not None:
        log.warning("[PoolHealthSnapshot] Scheduler already started.")
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        run_snapshot,
        "cron",
        minute=0,
        second=0,
        id="pool_health_snapshot",
        name="账号池健康分快照",
        replace_existing=True,
        misfire_grace_time=300,
    )
    _scheduler.start()
    log.info("[PoolHealthSnapshot] Scheduler started (hourly).")


def stop_scheduler() -> None:
    """在 FastAPI lifespan 关闭阶段调用."""
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("[PoolHealthSnapshot] Scheduler stopped.")
