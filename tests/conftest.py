"""Pytest 全局配置.

在所有测试运行前预先 mock 重量级依赖（docker/sqlalchemy/redis 等），
pydantic / fastapi / starlette 等 Web 框架保留真实包，
以便 schema 单元测试能验证真实 Pydantic 行为。

对于 test_phase2_task4.py 等需要真实 pydantic 的测试：
  - 直接导入 real_modules 中的包即可（conftest 不会覆盖它们）
  - 对于需要 mock 的重型依赖（如 docker/sqlalchemy 主模块），
    _AutoMock 自动将嵌套子模块也设为 mock，确保导入链不断裂
"""

import sys
from types import ModuleType
from unittest.mock import MagicMock


class _AutoMock(MagicMock):
    """MagicMock 增强版：支持嵌套子模块的链式属性访问.

    普通 MagicMock 在 `from sqlalchemy.ext.asyncio import ...` 时
    会因为 `sqlalchemy` 被 mock 成普通对象而无法访问 `ext` 属性。
    _AutoMock 自动将所有子模块访问也返回 mock 对象。
    """

    def __getattr__(self, name: str):
        if name.startswith("_"):
            return super().__getattr__(name)
        result = _AutoMock()
        setattr(self, name, result)
        return result


# 需要 mock 的模块（键=模块名，值=模块对象或 None）
_MOCK_MODULES = {
    # 数据库
    "sqlalchemy": _AutoMock(),
    "sqlalchemy.ext": _AutoMock(),
    "sqlalchemy.ext.asyncio": _AutoMock(),
    "sqlalchemy.orm": _AutoMock(),
    "sqlalchemy.dialects": _AutoMock(),
    "sqlalchemy.dialects.postgresql": _AutoMock(),
    "asyncpg": _AutoMock(),
    # Redis
    "redis": _AutoMock(),
    "redis.asyncio": _AutoMock(),
    # 容器
    "docker": _AutoMock(),
    "docker.models": _AutoMock(),
    "docker.models.containers": _AutoMock(),
    # 重试
    "tenacity": _AutoMock(),
    "tenacity.stop": _AutoMock(),
    "tenacity.wait": _AutoMock(),
    "tenacity.retry": _AutoMock(),
    # 加密
    "cryptography": _AutoMock(),
    "cryptography.fernet": _AutoMock(),
    # 日志（仅主模块 mock）
    "loguru": _AutoMock(),
    # Alembic
    "alembic": _AutoMock(),
    "alembic.runtime": _AutoMock(),
    # Arq 任务队列
    "arq": _AutoMock(),
    "arq.connections": _AutoMock(),
    # APScheduler
    "apscheduler": _AutoMock(),
    "apscheduler.schedulers": _AutoMock(),
    "apscheduler.schedulers.base": _AutoMock(),
    # 注意：不 mock httpx，因为 starlette.testclient 依赖它
    # mock httpx 会导致 WebSocketDenialResponse 元类冲突
}


# 真实包（conftest 不会覆盖它们，让测试使用真实实现）
# 已在 requirements.txt 中的：pydantic, pydantic_settings, fastapi, starlette, redis 等
_REAL_PACKAGES = {
    "pydantic",
    "pydantic.errors",
    "pydantic.fields",
    "pydantic.functional_validators",
    "pydantic.functional_serializers",
    "pydantic.json_schema",
    "pydantic.main",
    "pydantic.type_adapter",
    "pydantic.utils",
    "pydantic.version",
    "pydantic.warnings",
    "pydantic_settings",
    "pydantic_settings.base_settings",
    "pydantic_settings.common",
    "pydantic_settings.sources",
    "pydantic_settings.types",
    "pydantic_settings.utils",
    "fastapi",
    "fastapi.applications",
    "fastapi.backgroundtasks",
    "fastapi.concurrency",
    "fastapi.dependencies",
    "fastapi.dependencies.models",
    "fastapi.dependencies.utils",
    "fastapi.encoders",
    "fastapi.exception_handlers",
    "fastapi.exceptions",
    "fastapi.middleware.cors",
    "fastapi.openapi",
    "fastapi.openapi.constants",
    "fastapi.openapi.models",
    "fastapi.openapi.utils",
    "fastapi.params",
    "fastapi.requests",
    "fastapi.responses",
    "fastapi.routing",
    "fastapi.types",
    "fastapi.utils",
    "fastapi.wsgi",
    "starlette",
    "starlette.applications",
    "starlette.backgroundtasks",
    "starlette.constants",
    "starlette.convertors",
    "starlette.datastructures",
    "starlette.exceptions",
    "starlette.formparsers",
    "starlette.middleware",
    "starlette.middleware.base",
    "starlette.middleware.cors",
    "starlette.requests",
    "starlette.responses",
    "starlette.routing",
    "starlette.status",
    "starlette.testclient",
    "starlette.types",
    "starlette.websockets",
    "uvicorn",
    "uvicorn.config",
    "uvicorn.logging",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.server",
    "uvicorn.supervisors",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.uvloop",
    "httpx",
    "httpcore",
    "h11",
    "anyio",
    "click",
}


# 应用 mock（覆盖仅当模块未在 sys.modules 中时）
for name, mock in _MOCK_MODULES.items():
    if name not in sys.modules:
        sys.modules[name] = mock
