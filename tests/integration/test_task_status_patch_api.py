"""集成测试：任务状态 PATCH 回写 API。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy import select

from master.api.dependencies import get_db, verify_api_key, get_redis
from master.core.database import async_session_maker
from master.main import app
from master.models import PlatformConfig, TaskLog
from master.models.enums import PlatformStatus, TaskStatus


class _FakeRedis:
    async def aclose(self) -> None:
        return None


@pytest.fixture()
def api_app() -> FastAPI:
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[verify_api_key] = _override_verify_api_key
    app.dependency_overrides[get_redis] = _override_get_redis
    yield app
    app.dependency_overrides.clear()


async def _override_get_db():
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _override_verify_api_key() -> str:
    return "test-api-key"


def _override_get_redis():
    async def _gen():
        yield _FakeRedis()
    return _gen()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_patch_task_status_accepts_json_body(api_app: FastAPI) -> None:
    """验证 PATCH /tasks/{task_id} 接收 JSON body 并更新字段。"""
    async with async_session_maker() as session:
        platform = PlatformConfig(platform_key="cursor", name="Cursor", status=PlatformStatus.ENABLED.value)
        session.add(platform)
        await session.flush()
        task = TaskLog(platform_id=platform.id, status=TaskStatus.REGISTERING.value)
        session.add(task)
        await session.flush()
        task_id = task.id
        await session.commit()

    client = TestClient(api_app)
    resp = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers={"X-Api-Key": "test-api-key"},
        json={
            "status": TaskStatus.WAITING_CODE.value,
            "container_id": "container-123",
            "machine_id": "machine-abc",
            "error_message": "temporary issue",
            "source": "manual",
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["code"] == 0
    assert payload["data"]["status"] == TaskStatus.WAITING_CODE.value

    async with async_session_maker() as session:
        updated = await session.get(TaskLog, task_id)
        assert updated is not None
        assert updated.status == TaskStatus.WAITING_CODE.value
        assert updated.container_id == "container-123"
        assert updated.machine_id == "machine-abc"
        assert updated.error_message == "temporary issue"
        assert updated.source == "manual"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_patch_task_status_rejects_illegal_transition(api_app: FastAPI) -> None:
    """验证非法状态流转会被 API 拒绝。"""
    async with async_session_maker() as session:
        platform = PlatformConfig(platform_key="cursor", name="Cursor", status=PlatformStatus.ENABLED.value)
        session.add(platform)
        await session.flush()
        task = TaskLog(platform_id=platform.id, status=TaskStatus.SUCCESS.value)
        session.add(task)
        await session.flush()
        task_id = task.id
        await session.commit()

    client = TestClient(api_app)
    resp = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers={"X-Api-Key": "test-api-key"},
        json={"status": TaskStatus.REGISTERING.value},
    )
    assert resp.status_code == 400
    assert "Illegal task status transition" in resp.json()["detail"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_patch_task_status_rejects_invalid_status(api_app: FastAPI) -> None:
    """验证非法状态值会被 API 拒绝。"""
    async with async_session_maker() as session:
        platform = PlatformConfig(platform_key="cursor", name="Cursor", status=PlatformStatus.ENABLED.value)
        session.add(platform)
        await session.flush()
        task = TaskLog(platform_id=platform.id, status=TaskStatus.REGISTERING.value)
        session.add(task)
        await session.flush()
        task_id = task.id
        await session.commit()

    client = TestClient(api_app)
    resp = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers={"X-Api-Key": "test-api-key"},
        json={"status": "RUNNING"},
    )
    assert resp.status_code == 422 or resp.status_code == 400
