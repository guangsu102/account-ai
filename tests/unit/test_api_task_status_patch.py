"""PATCH /tasks/{task_id} JSON body 回写 API 测试。"""

from __future__ import annotations

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from master.api.schemas_base import TASK_STATUS_VALUES, TaskStatusUpdateRequest
from master.api.tasks import router as tasks_router
from master.api.tasks_ops import router as tasks_ops_router
from master.models.enums import TaskStatus


class _DummyTask:
    def __init__(self, task_id: int, status: str = "REGISTERING") -> None:
        self.id = task_id
        self.status = status
        self.container_id = None
        self.machine_id = None
        self.error_message = None
        self.source = None
        self.finished_at = None
        self.updated_at = None


class _DummyDb:
    def __init__(self, task: _DummyTask | None) -> None:
        self.task = task
        self.flushed = False

    async def get(self, model, task_id: int):  # noqa: ANN001
        return self.task if self.task and self.task.id == task_id else None

    async def flush(self) -> None:
        self.flushed = True


async def _override_db():
    return _DummyDb(_DummyTask(1))


async def _override_api_key():
    return "dummy"


class _DummyRedis:
    """模拟 Redis 客户端，支持 async with 和 aclose."""
    async def aclose(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


async def _override_redis():
    return _DummyRedis()


def _make_app(db: _DummyDb) -> FastAPI:
    app = FastAPI()
    app.include_router(tasks_router)
    app.include_router(tasks_ops_router)
    app.dependency_overrides.clear()
    app.dependency_overrides = {}
    from master.api import tasks as tasks_module

    app.dependency_overrides[tasks_module.DbSession] = lambda: db
    app.dependency_overrides[tasks_module.ApiKey] = _override_api_key
    app.dependency_overrides[tasks_module.RedisClient] = _override_redis
    return app


def test_patch_task_status_accepts_json_body_and_updates_task_fields() -> None:
    db = _DummyDb(_DummyTask(1, status="REGISTERING"))
    app = _make_app(db)
    client = TestClient(app)

    response = client.patch(
        "/tasks/1",
        json={
            "status": "WAITING_CODE",
            "container_id": "container-1",
            "machine_id": "machine-1",
            "error_message": "",
            "source": "manual",
            "finished_at": "2026-05-25T10:00:00Z",
        },
        headers={"X-Api-Key": "dummy"},
    )

    assert response.status_code == 200
    assert response.json()["code"] == 0
    assert db.task is not None
    assert db.task.status == "WAITING_CODE"
    assert db.task.container_id == "container-1"
    assert db.task.machine_id == "machine-1"
    assert db.task.source == "manual"
    assert db.task.finished_at is not None
    assert db.flushed is True


def test_patch_task_status_rejects_illegal_task_state_transition() -> None:
    db = _DummyDb(_DummyTask(1, status="SUCCESS"))
    app = _make_app(db)
    client = TestClient(app)

    response = client.patch(
        "/tasks/1",
        json={"status": "REGISTERING"},
        headers={"X-Api-Key": "dummy"},
    )

    assert response.status_code == 400
    assert "Illegal task status transition" in response.json()["detail"]
    assert db.task is not None
    assert db.task.status == "SUCCESS"


def test_patch_task_status_rejects_invalid_task_state() -> None:
    db = _DummyDb(_DummyTask(1, status="REGISTERING"))
    app = _make_app(db)
    client = TestClient(app)

    response = client.patch(
        "/tasks/1",
        json={"status": "RUNNING"},
        headers={"X-Api-Key": "dummy"},
    )

    assert response.status_code == 400
    assert "Invalid task status" in response.json()["detail"]


def test_task_status_update_request_rejects_queued() -> None:
    with pytest.raises(ValidationError) as exc_info:
        TaskStatusUpdateRequest(status="QUEUED")

    assert "Invalid task status: QUEUED" in str(exc_info.value)


def test_task_status_update_request_accepts_formal_status() -> None:
    req = TaskStatusUpdateRequest(status=TaskStatus.WAITING_CODE.value)

    assert req.status == TaskStatus.WAITING_CODE.value
    assert "QUEUED" not in TASK_STATUS_VALUES


def test_patch_task_status_handles_queued_task_without_crash() -> None:
    db = _DummyDb(_DummyTask(1, status="QUEUED"))
    app = _make_app(db)
    client = TestClient(app)

    response = client.patch(
        "/tasks/1",
        json={"status": "REGISTERING"},
        headers={"X-Api-Key": "dummy"},
    )

    assert response.status_code == 400
    assert "Illegal task status transition" in response.json()["detail"]
    assert db.task is not None
    assert db.task.status == "QUEUED"
    assert db.flushed is False
