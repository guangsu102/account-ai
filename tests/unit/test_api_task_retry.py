"""POST /tasks/{task_id}/retry 重试接口测试。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from master.api.tasks import router as tasks_router
from master.api.tasks_ops import router as tasks_ops_router


class _DummyEmailAsset:
    def __init__(self, asset_id: int, status: str = "AVAILABLE") -> None:
        self.id = asset_id
        self.email = "user@example.com"
        self.status = status
        self.assigned_at = None
        self.proxy_url = ""

    def decrypt_password(self, fernet) -> str:  # noqa: ANN001
        return "password-123"


class _DummyPlatform:
    def __init__(self, platform_id: int = 1) -> None:
        self.id = platform_id
        self.platform_key = "cursor"
        self.mail_sender = "noreply@example.com"
        self.mail_keyword = "verify"
        self.promo_code = "PROMO"
        self.upgrade_strategy = "NONE"


class _DummyTask:
    def __init__(self, task_id: int, status: str = "FAILED") -> None:
        self.id = task_id
        self.platform_id = 1
        self.email_asset_id = 10
        self.status = status
        self.webhook_url = "https://webhook.example.com"
        self.source = "manual"
        self.credit_card_id = 0
        self.retry_count = 0
        self.error_message = "boom"
        self.screenshot_base64 = "abc"
        self.step_detail = "step"
        self.sub_status = "FAILED"
        self.started_at = None
        self.finished_at = None
        self.updated_at = None


class _DummyResult:
    def __init__(self, value):  # noqa: ANN001
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _DummyDb:
    def __init__(self, task: _DummyTask | None, email_asset: _DummyEmailAsset | None, platform: _DummyPlatform | None) -> None:
        self.task = task
        self.email_asset = email_asset
        self.platform = platform
        self.committed = False

    async def get(self, model, obj_id: int):  # noqa: ANN001
        name = getattr(model, "__name__", "")
        if name == "TaskLog":
            return self.task if self.task and self.task.id == obj_id else None
        if name == "EmailAsset":
            return self.email_asset if self.email_asset and self.email_asset.id == obj_id else None
        if name == "PlatformConfig":
            return self.platform if self.platform and self.platform.id == obj_id else None
        return None

    async def execute(self, query):  # noqa: ANN001
        return _DummyResult(self.platform)

    async def commit(self) -> None:
        self.committed = True


class _DummyQueueService:
    def __init__(self, redis_client) -> None:  # noqa: ANN001
        self.redis_client = redis_client
        self.enqueued = []

    async def enqueue_register_task_or_raise(self, **kwargs):  # noqa: ANN001
        self.enqueued.append(kwargs)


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
    from master.api import tasks as tasks_module

    app.dependency_overrides[tasks_module.DbSession] = lambda: db
    app.dependency_overrides[tasks_module.ApiKey] = _override_api_key
    app.dependency_overrides[tasks_module.RedisClient] = _override_redis
    return app


def test_retry_task_requeues_failed_task() -> None:
    db = _DummyDb(_DummyTask(1, status="FAILED"), _DummyEmailAsset(10), _DummyPlatform())
    app = _make_app(db)
    client = TestClient(app)

    from master.api import tasks as tasks_module

    original_queue_service = tasks_module.TaskQueueService
    tasks_module.TaskQueueService = _DummyQueueService
    try:
        response = client.post("/tasks/1/retry", headers={"X-Api-Key": "dummy"})
    finally:
        tasks_module.TaskQueueService = original_queue_service

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["task_id"] == 1
    assert body["data"]["status"] == "QUEUED"
    assert body["data"]["retry_count"] == 1
    assert db.task is not None
    assert db.task.status == "QUEUED"
    assert db.task.retry_count == 1
    assert db.task.error_message is None
    assert db.task.screenshot_base64 is None
    assert db.task.step_detail is None
    assert db.task.sub_status is None
    assert db.committed is True


def test_retry_task_rejects_non_failed_task() -> None:
    db = _DummyDb(_DummyTask(1, status="SUCCESS"), _DummyEmailAsset(10), _DummyPlatform())
    app = _make_app(db)
    client = TestClient(app)

    response = client.post("/tasks/1/retry", headers={"X-Api-Key": "dummy"})

    assert response.status_code == 200
    assert response.json()["code"] == 400
    assert "cannot be retried" in response.json()["message"]
