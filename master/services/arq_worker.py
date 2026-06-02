"""Arq Worker 独立入口脚本.

作为独立进程运行，消费 Redis 队列中的注册任务和 Token 刷新任务，
调用 DockerScheduler 启动 Worker 容器执行 RPA 自动化。

启动方式：
    python -m master.services.arq_worker

或使用 uvicorn（与 FastAPI 共享进程）：
    uvicorn master.services.arq_worker:app --host 0.0.0.0 --port 8001

本模块提供两种启动方式：
- run_worker(): 命令行启动 Arq Worker（推荐生产使用）
- app: FastAPI 应用（可选，供共享进程模式）

设计要点：
- 独立进程：与 Master FastAPI 解耦，崩溃不影响 API
- Redis 连接：使用 master/core/redis_pool.py 的连接池
- Cron 定时任务：内置账号池补充调度（每分钟检查一次）
- 优雅关闭：SIGTERM 信号处理，确保正在执行的任务完成
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys
import time
from typing import Any

from master.core.config import settings
from master.core.logging import log
from master.core.redis_pool import pool
from master.services import worker_logic as wl
from master.services.task_reconciler import reconcile_pending_tasks
from master.services.task_watchdog import scan_orphan_tasks


# =============================================================================
# Arq Worker Settings
# =============================================================================


def worker_settings() -> dict[str, Any]:
    """Arq Worker 全局配置.

    传递给 arq.Worker() 的配置字典。

    Returns:
        dict: 包含 Redis 连接、超时、并发等配置
    """
    return {
        # Redis 连接（使用 Docker Compose 中的服务名）
        "redis_host": settings.redis.host,
        "redis_port": settings.redis.port,
        "redis_database": settings.redis.db,
        "redis_password": settings.redis.password or None,
        # 并发与超时
        "burst": False,  # 持续处理，非突发模式
        "max_jobs": settings.max_concurrent_workers,  # 最大并发任务数
        "timeout": settings.task_timeout,  # 单任务超时（秒）
        "graceful_timeout": 30,  # 优雅关闭超时
        # 结果存储
        "keep_result": 3600,  # 保留结果 1 小时
        "keep_result_forever": False,
        # 重试配置
        "max_retries": 3,
        "retry_delay": 60,  # 重试延迟（秒）
        # 队列名称
        "queue_name": "master:register_queue",
    }


# =============================================================================
# Arq Job Functions 注册表
# =============================================================================
# Arq 通过函数名查找 Job Function，所有 Job Function 必须在此字典中注册。
# 函数名即 Job 名称，可在 enqueue_job() 时引用。
# =============================================================================

async def process_register_task(ctx: dict, job_id: str) -> dict[str, Any]:
    """处理注册任务.

    从 Redis 队列弹出一个任务，调用 DockerScheduler 启动 Worker 容器。

    Args:
        ctx: Arq 上下文（包含 redis 连接）
        job_id: 任务 ID

    Returns:
        dict: 执行结果
    """
    return await wl.process_register_task(ctx, job_id)


async def process_refresh_token_task(ctx: dict, job_id: str) -> dict[str, Any]:
    """处理 Token 刷新任务.

    Args:
        ctx: Arq 上下文
        job_id: 任务 ID

    Returns:
        dict: 刷新结果
    """
    return await wl.process_refresh_token_task(ctx, job_id)


async def check_pool_replenishment(ctx: dict) -> dict[str, Any]:
    """定时检查账号池并触发补号任务.

    由 Cron 触发，每分钟执行一次。

    Args:
        ctx: Arq 上下文

    Returns:
        dict: 检查结果
    """
    return await wl.check_pool_replenishment(ctx)


# =============================================================================
# Cron 定时任务配置
# =============================================================================


def cron_settings() -> list[Any]:
    """Cron 定时任务配置列表.

    Returns:
        list[cron]: Arq Cron 配置
    """
    # Phase 9: 账号池补充调度已迁移到 APScheduler (pool_replenishment_scheduler.py)，
    # 理由：Arq Cron 固定每分钟触发，无法支持各平台不同的 pool_interval_seconds 间隔；
    # APScheduler 每 30s 全局轮询 + 应用层间隔控制更灵活。
    return []


# =============================================================================
# Worker 启动函数
# =============================================================================


async def run_worker() -> None:
    """启动队列 Worker（独立进程模式）.

    当前生产任务由 TaskQueueService 写入 Redis List：
    `master:register_queue` / `master:refresh_token_queue`。这里直接轮询
    List 并复用 worker_logic 的处理函数，避免依赖 arq 的 enqueue_job
    数据结构和版本差异。
    """
    log.info("Queue Worker 启动中...")

    # 初始化 Redis 连接池
    await pool.initialize()
    redis_client = await pool.get_client()
    stop_event = asyncio.Event()

    # 信号处理：优雅关闭
    def handle_sigterm() -> None:
        log.info("收到终止信号，Queue Worker 准备关闭...")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, handle_sigterm)
        except NotImplementedError:
            # Windows 不支持 add_signal_handler，使用 signal.signal
            signal.signal(sig, lambda s, f: handle_sigterm())

    try:
        log.info(
            "Queue Worker 已启动: register_queue=master:register_queue "
            "refresh_queue=master:refresh_token_queue"
        )
        ctx = {"redis": redis_client}
        job_seq = 0
        last_reconcile = 0.0

        while not stop_event.is_set():
            processed = False

            if await redis_client.llen("master:register_queue") > 0:
                job_seq += 1
                await process_register_task(ctx, f"register-{job_seq}")
                processed = True

            if await redis_client.llen("master:refresh_token_queue") > 0:
                job_seq += 1
                await process_refresh_token_task(ctx, f"refresh-{job_seq}")
                processed = True

            now = time.monotonic()
            if now - last_reconcile >= 60:
                last_reconcile = now
                with contextlib.suppress(Exception):
                    await scan_orphan_tasks(ctx)
                with contextlib.suppress(Exception):
                    await reconcile_pending_tasks(ctx)

            if not processed:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop_event.wait(), timeout=1.0)
    except KeyboardInterrupt:
        log.info("Queue Worker 手动中断，关闭中...")
    finally:
        await pool.close()
        log.info("Queue Worker 已关闭")


# =============================================================================
# 可选：FastAPI 应用入口（共享进程模式，供监控接口使用）
# =============================================================================


async def start_worker_in_process() -> None:
    """在当前进程内启动 Worker（非独立进程）.

    用于测试或与 FastAPI 共享进程的场景。
    注意：此模式下 Worker 和 FastAPI 共用同一事件循环。
    """
    from fastapi import FastAPI

    app = FastAPI(title="Arq Worker Internal API")

    @app.get("/worker/health")
    async def worker_health() -> dict[str, str]:
        return {"status": "healthy", "role": "worker"}

    @app.get("/worker/stats")
    async def worker_stats() -> dict[str, Any]:
        from arq.inspect import Inspect

        redis_client = await pool.get_client()
        inspector = Inspect(redis=redis_client)
        queue_len = await redis_client.llen(worker_settings()["queue_name"])
        return {
            "queue_name": worker_settings()["queue_name"],
            "queue_length": queue_len,
        }

    return app


# =============================================================================
# 入口点
# =============================================================================


if __name__ == "__main__":
    print("=" * 60)
    print("  Cursor Account System — Arq Worker")
    print("=" * 60)
    print(f"  Redis: {settings.redis.host}:{settings.redis.port}/{settings.redis.db}")
    print(f"  Queue: {worker_settings()['queue_name']}")
    print(f"  Max Jobs: {worker_settings()['max_jobs']}")
    print("=" * 60)

    asyncio.run(run_worker())
