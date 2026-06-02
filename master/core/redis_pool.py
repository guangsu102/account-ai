"""Redis 连接池管理模块.

为 Arq Worker 和其他异步模块提供统一的 Redis 连接池管理。
与 FastAPI 依赖注入中的 get_redis() 分离，此模块为 Worker 提供独立管理生命周期。

设计要点：
- Arq Worker 作为独立进程运行，不依赖 FastAPI 生命周期
- 连接池在 Worker 进程内全局管理
- 与 master/core/config.py 的 RedisSettings 保持一致
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import redis.asyncio as redis

from master.core.config import settings
from master.core.logging import log


async def check_redis_persistence(redis_client: redis.Redis | None = None) -> None:
    """验证 Redis 持久化配置。

    生产环境至少需要启用 AOF 或 RDB 其中一种，否则重启会丢失队列任务。
    若未传入连接，则使用当前全局连接池获取客户端。
    """
    client = redis_client or await pool.get_client()

    config = await client.config_get("appendonly")
    save_config = await client.config_get("save")

    aof_enabled = str(config.get("appendonly", "no")).lower() == "yes"
    rdb_enabled = bool(str(save_config.get("save", "")).strip())

    if not (aof_enabled or rdb_enabled):
        raise RuntimeError(
            "Redis 未启用持久化！生产环境必须配置 AOF 或 RDB。请设置 appendonly yes 或 save 策略。"
        )


# =============================================================================
# 连接池单例
# =============================================================================


class RedisPool:
    """Redis 异步连接池管理器.

    提供 get() / close() 语义，支持连接池复用。
    与 FastAPI 路由中的 get_redis() 依赖注入互补，
    此处用于 Arq Worker 等不经过 FastAPI 的场景。

    Usage:
        from master.core.redis_pool import pool

        async with pool.get() as client:
            await client.get("key")

        # 或直接获取客户端
        client = await pool.get_client()
    """

    __slots__ = ("_client", "_initialized")

    def __init__(self) -> None:
        self._client: redis.Redis | None = None
        self._initialized = False

    async def initialize(self) -> None:
        """初始化连接池，建立与 Redis 的连接."""
        if self._initialized:
            return

        try:
            self._client = redis.from_url(
                settings.redis.url,
                decode_responses=False,  # 二进制模式（用于 pipeline / lock 等）
                encoding="utf-8",
            )
            await self._client.ping()
            self._initialized = True
            log.info(
                f"Redis 连接池初始化成功: "
                f"host={settings.redis.host} port={settings.redis.port} db={settings.redis.db}"
            )
        except Exception as e:
            log.error(f"Redis 连接池初始化失败: {e}")
            raise

    async def close(self) -> None:
        """关闭连接池，释放所有连接资源."""
        if self._client:
            await self._client.aclose()
            self._client = None
            self._initialized = False
            log.info("Redis 连接池已关闭")

    async def get_client(self) -> redis.Redis:
        """获取 Redis 客户端实例.

        Returns:
            redis.Redis: 异步 Redis 客户端

        Raises:
            RuntimeError: 连接池未初始化
        """
        if not self._initialized or self._client is None:
            await self.initialize()
        return self._client  # type: ignore[return-value]

    @asynccontextmanager
    async def get(self) -> AsyncIterator[redis.Redis]:
        """上下文管理器方式获取 Redis 客户端.

        Yields:
            redis.Redis: 异步 Redis 客户端

        示例:
            async with pool.get() as client:
                await client.set("key", "value")
        """
        client = await self.get_client()
        try:
            yield client
        except Exception:
            # 连接异常时尝试重新初始化
            self._initialized = False
            raise


# 全局连接池实例
pool = RedisPool()


# =============================================================================
# 便捷访问函数（供其他模块使用）
# =============================================================================


async def get_redis_client() -> redis.Redis:
    """获取 Redis 客户端（便捷函数）.

    Returns:
        redis.Redis: 异步 Redis 客户端
    """
    return await pool.get_client()


# =============================================================================
# Arq 配置
# =============================================================================


def get_arq_settings() -> dict:
    """获取 Arq Worker 配置字典.

    Returns:
        dict: 包含 Redis 连接参数和 Worker 配置的字典，
              传入 arq.Worker(coroutine, settings)
    """
    return {
        "redis_host": settings.redis.host,
        "redis_port": settings.redis.port,
        "redis_database": settings.redis.db,
        "redis_password": settings.redis.password or None,
        "burst": False,  # 非突发模式，持续处理队列
        "max_jobs": 10,  # 最多同时处理 10 个任务
        "timeout": settings.task_timeout,  # 任务超时时间（秒）
        "graceful_timeout": 30,  # 优雅关闭超时
    }