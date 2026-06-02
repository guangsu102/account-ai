"""任务一次性密钥管理服务.

Phase 1 安全修复：Worker 不再通过 ENV 接收信用卡明文，而是通过
一次性 TASK_SECRET 向 Master 拉取内部凭据。

实现策略：
- Master 生成随机 secret，存入 Redis，设置 TTL
- Worker 请求内部接口时，通过 TASK_SECRET 校验并消费
- secret 只能成功校验一次，成功后立即删除
"""

from __future__ import annotations

import secrets

from master.core.redis_pool import get_redis_client

TASK_SECRET_TTL_SECONDS = 600
TASK_SECRET_PREFIX = "task:secret:"


async def create_task_secret(task_id: int) -> str:
    """为指定任务生成一次性密钥并写入 Redis。"""
    secret = secrets.token_urlsafe(32)
    redis_client = await get_redis_client()
    await redis_client.set(f"{TASK_SECRET_PREFIX}{task_id}", secret, ex=TASK_SECRET_TTL_SECONDS)
    return secret


async def consume_task_secret(task_id: int, provided_secret: str) -> bool:
    """校验并消费一次性密钥。"""
    redis_client = await get_redis_client()
    key = f"{TASK_SECRET_PREFIX}{task_id}"
    stored_secret = await redis_client.get(key)
    if not stored_secret:
        return False

    stored_value = stored_secret.decode() if isinstance(stored_secret, (bytes, bytearray)) else str(stored_secret)
    if stored_value != provided_secret:
        return False

    await redis_client.delete(key)
    return True
