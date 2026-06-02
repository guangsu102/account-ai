"""Zombie Lease Cleaner - 租约僵尸清理服务.

方案A Phase 1：定期扫描 Redis 中的过期租约（TTL 已到期但未被 checkin 的租约），
自动归还账号，防止渠道服务崩溃导致账号永久锁死。

运行机制：
  - 每 60 秒扫描一次 Redis `pool:lease:*` 键
  - 检查租约是否已过期（checked_out_at + TTL < now）
  - 过期租约自动删除（Redis TTL 机制已处理大部分情况）
  - 记录日志供监控
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import redis.asyncio as aioredis
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from master.core.config import settings
from master.core.logging import log

# 全局调度器实例
_scheduler: AsyncIOScheduler | None = None

# 扫描间隔（秒）
SCAN_INTERVAL_SECONDS = 60


async def _clean_zombie_leases() -> None:
    """扫描并清理僵尸租约.

    Redis 的 TTL 机制已自动删除过期键，此任务主要用于：
      1. 统计僵尸租约数量（监控指标）
      2. 记录日志供排查问题
      3. 兜底清理（防止 Redis TTL 失效）
    """
    redis_client = aioredis.from_url(
        settings.redis.url,
        decode_responses=True,
        encoding="utf-8",
    )

    try:
        # 扫描所有租约键
        lease_keys = await redis_client.keys("pool:lease:*")
        if not lease_keys:
            log.debug("[ZombieLeaseC leaner] No active leases found.")
            return

        now_ts = datetime.now(UTC).timestamp()
        zombie_count = 0
        active_count = 0

        for key in lease_keys:
            raw = await redis_client.get(key)
            if not raw:
                # 键在扫描期间被删除（正常 checkin 或 TTL 过期）
                continue

            try:
                lease_data = json.loads(raw)
                checked_out_at_str = lease_data.get("checked_out_at")
                if not checked_out_at_str:
                    log.warning(f"[ZombieLeaseC leaner] Lease {key} missing checked_out_at, deleting.")
                    await redis_client.delete(key)
                    zombie_count += 1
                    continue

                checked_out_at = datetime.fromisoformat(checked_out_at_str).timestamp()
                lease_age = now_ts - checked_out_at

                # 租约年龄超过 TTL + 60s 视为僵尸（TTL 应该已自动删除，但仍存在）
                ttl = settings.lease_ttl_seconds or 300
                if lease_age > (ttl + 60):
                    platform = lease_data.get("platform", "unknown")
                    pool_id = lease_data.get("pool_id", "unknown")
                    log.warning(
                        f"[ZombieLeaseC leaner] Detected zombie lease: {key}, "
                        f"platform={platform}, pool_id={pool_id}, age={lease_age:.0f}s, deleting."
                    )
                    await redis_client.delete(key)
                    zombie_count += 1
                else:
                    active_count += 1

            except Exception as exc:
                log.error(f"[ZombieLeaseC leaner] Failed to process lease {key}: {exc}")
                # 损坏的租约直接删除
                await redis_client.delete(key)
                zombie_count += 1

        if zombie_count > 0:
            log.info(
                f"[ZombieLeaseC leaner] Cleaned {zombie_count} zombie leases, "
                f"{active_count} active leases remain."
            )
        else:
            log.debug(f"[ZombieLeaseC leaner] All {active_count} leases are healthy.")

    except Exception as exc:
        log.error(f"[ZombieLeaseC leaner] Scan failed: {exc}")
    finally:
        await redis_client.aclose()


def start_scheduler() -> None:
    """启动僵尸租约清理调度器."""
    global _scheduler

    if _scheduler is not None:
        log.warning("[ZombieLeaseC leaner] Scheduler already running, skipping start.")
        return

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        _clean_zombie_leases,
        trigger="interval",
        seconds=SCAN_INTERVAL_SECONDS,
        id="zombie_lease_cleaner",
        name="Zombie Lease Cleaner",
        replace_existing=True,
        max_instances=1,
    )
    _scheduler.start()
    log.info(f"[ZombieLeaseC leaner] Scheduler started (interval={SCAN_INTERVAL_SECONDS}s).")


def stop_scheduler() -> None:
    """停止僵尸租约清理调度器."""
    global _scheduler

    if _scheduler is None:
        log.warning("[ZombieLeaseC leaner] Scheduler not running, skipping stop.")
        return

    _scheduler.shutdown(wait=True)
    _scheduler = None
    log.info("[ZombieLeaseC leaner] Scheduler stopped.")


async def run_cleaner_once() -> None:
    """手动触发一次清理（供测试或手动调用）."""
    log.info("[ZombieLeaseC leaner] Manual cleanup triggered.")
    await _clean_zombie_leases()
