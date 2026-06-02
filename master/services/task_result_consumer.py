"""Worker 任务结果 Redis Stream 消费器.

负责消费 `master:task:results`，将 Worker 上报的任务结果转换为标准
WorkerCallbackRequest 并复用现有回调处理逻辑完成落库。

失败重试策略：
- 单条消息处理失败时，保留 pending 状态并重试
- 重试超过 3 次写入 DLQ: `master:task:results:dlq`
- 支持从 DLQ 读取并重放到主 Stream
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import redis.asyncio as redis
from loguru import logger as log

from master.api.callback import apply_worker_callback
from master.api.schemas import WorkerCallbackRequest
from master.core.config import settings
from master.core.database import async_session_maker
from master.core.redis_pool import get_redis_client

STREAM_KEY = "master:task:results"
DLQ_KEY = "master:task:results:dlq"
CONSUMER_GROUP = "master-task-results"
CONSUMER_NAME = f"consumer-{settings.api_port}"
MAX_RETRY = 3

_task: asyncio.Task | None = None
_stop_event = asyncio.Event()


async def _ensure_group(client: redis.Redis) -> None:
    try:
        await client.xgroup_create(STREAM_KEY, CONSUMER_GROUP, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _fetch_pending(client: redis.Redis) -> list[tuple[bytes, list[tuple[bytes, dict[bytes, bytes]]]]]:
    return await client.xreadgroup(
        groupname=CONSUMER_GROUP,
        consumername=CONSUMER_NAME,
        streams={STREAM_KEY: ">"},
        count=10,
        block=1000,
    )


async def _ack_to_dlq(
    client: redis.Redis,
    msg_id: bytes,
    payload_raw: str,
    task_id_raw: str,
    error_message: str,
) -> None:
    await client.xack(STREAM_KEY, CONSUMER_GROUP, msg_id)
    await client.xadd(
        DLQ_KEY,
        {
            "payload": payload_raw,
            "task_id": task_id_raw,
            "error": error_message,
            "failed_at": datetime.now(UTC).isoformat(),
            "source_msg_id": msg_id.decode(),
        },
    )
    await client.xdel(STREAM_KEY, msg_id)


async def _process_message(client: redis.Redis, msg_id: bytes, fields: dict[bytes, bytes]) -> None:
    payload_raw = fields.get(b"payload", b"{}").decode("utf-8")
    task_id_raw = fields.get(b"task_id", b"0").decode("utf-8")
    retry_key = f"{STREAM_KEY}:retry:{msg_id.decode()}"

    try:
        payload = json.loads(payload_raw)
        task_id = int(task_id_raw)
        body = WorkerCallbackRequest.model_validate(payload)
        async with async_session_maker() as db:
            await apply_worker_callback(task_id=task_id, body=body, db=db)
        await client.xack(STREAM_KEY, CONSUMER_GROUP, msg_id)
        await client.xdel(STREAM_KEY, msg_id)
        await client.delete(retry_key)
    except Exception as exc:
        retries = await client.incr(retry_key)
        await client.expire(retry_key, 3600)
        log.warning(
            f"[task-result-consumer] 消费失败 msg_id={msg_id.decode()} retries={retries} err={exc}"
        )
        if retries >= MAX_RETRY:
            await _ack_to_dlq(client, msg_id, payload_raw, task_id_raw, str(exc))
            await client.delete(retry_key)


async def _run_loop() -> None:
    client = await get_redis_client()
    await _ensure_group(client)
    while not _stop_event.is_set():
        messages = await _fetch_pending(client)
        if not messages:
            await asyncio.sleep(0.2)
            continue
        for _, entries in messages:
            for msg_id, fields in entries:
                await _process_message(client, msg_id, fields)


def start_consumer() -> None:
    global _task
    if _task and not _task.done():
        return
    _stop_event.clear()
    _task = asyncio.create_task(_run_loop())


def stop_consumer() -> None:
    _stop_event.set()


async def replay_dlq_item(dlq_stream_id: str) -> str:
    """从 DLQ 中读取一条失败记录并重放回主 Stream。"""
    client = await get_redis_client()
    entries = await client.xrange(DLQ_KEY, min=dlq_stream_id, max=dlq_stream_id, count=1)
    if not entries:
        raise ValueError(f"DLQ item {dlq_stream_id} not found")

    _, fields = entries[0]
    payload_raw = fields.get(b"payload", b"{}").decode("utf-8")
    task_id_raw = fields.get(b"task_id", b"0").decode("utf-8")
    new_id = await client.xadd(
        STREAM_KEY,
        {
            "payload": payload_raw,
            "task_id": task_id_raw,
            "replayed_from": dlq_stream_id,
        },
    )
    return new_id.decode() if isinstance(new_id, (bytes, bytearray)) else str(new_id)
