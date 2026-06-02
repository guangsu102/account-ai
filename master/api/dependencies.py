"""API 依赖注入模块.

提供 FastAPI 依赖项：API Key 认证、数据库会话、Redis 客户端等。
"""

from typing import Annotated, AsyncGenerator

import redis.asyncio as redis
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.config import settings
from master.core.database import async_session_maker


async def get_db() -> AsyncSession:
    """获取数据库会话的依赖项.

    Yields:
        AsyncSession: 异步数据库会话

    自动处理 commit / rollback / close。
    """
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_redis() -> AsyncGenerator[redis.Redis, None]:
    """获取 Redis 异步客户端的依赖项.

    Yields:
        redis.Redis: 异步 Redis 客户端

    自动处理连接关闭。
    """
    client = redis.from_url(
        settings.redis.url,
        decode_responses=False,
        encoding="utf-8",
    )
    try:
        yield client
    finally:
        await client.aclose()


def verify_api_key(x_api_key: Annotated[str, Header()]) -> str:
    """验证请求头中的 API Key.

    Args:
        x_api_key: 请求头 X-Api-Key

    Returns:
        str: 验证通过返回 API Key

    Raises:
        HTTPException: API Key 不匹配时返回 401
    """
    if x_api_key != settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API Key",
        )
    return x_api_key


# 常用依赖类型别名
DbSession = Annotated[AsyncSession, Depends(get_db)]
ApiKey = Annotated[str, Depends(verify_api_key)]
RedisClient = Annotated[redis.Redis, Depends(get_redis)]
