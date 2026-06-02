"""账号池管理器抽象基类。

方案A 多平台动态扩展设计：每个平台的账号池管理器实现此接口。
Checkout/Checkin API 通过 PoolManagerRegistry 动态加载对应平台的管理器，
核心代码无需为新增平台修改。

实现该基类后，新增平台只需：
  1. 实现一个继承 BasePoolManager 的子类
  2. 在 PoolManagerRegistry 注册
  3. （无需修改 pool_checkout.py / main.py 等核心代码）
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class CheckoutContext:
    """Checkout 返回给上层 API 的统一结构（平台无关）。

    Attributes:
        pool_id: 账号池记录主键
        account_id: 账号主键（accounts 表）
        credentials: 平台专属凭据字典（如 {"access_token": ..., "machine_id": ...}）
        proxy_endpoint: 注册时使用的代理端点字符串（可空），形如 socks5://user:pass@host:port
        user_agent: 注册时使用的浏览器 UA（可空）
        fingerprint: 完整设备指纹字典（可空），由 Worker 注册时采集
        release: 账号锁释放回调（无可释放锁时为 None），上层 API 在异常路径下应调用以避免锁泄漏
        extra: 平台专属附加信息（如 windsurf 的 quota_tier）
    """

    pool_id: int
    account_id: int
    credentials: dict[str, Any]
    proxy_endpoint: str | None = None
    user_agent: str | None = None
    fingerprint: dict[str, Any] | None = None
    release: Callable[[], Awaitable[None]] | None = None
    extra: dict[str, Any] | None = None


class BasePoolManager(ABC):
    """账号池管理器统一接口。

    每个平台需要实现此接口的子类（如 CursorPoolManagerAdapter / WindsurfPoolManagerAdapter）。
    """

    platform_key: str  # 子类必须设置，如 "cursor" / "windsurf"

    def __init__(self, session: AsyncSession, redis_client: redis.Redis) -> None:
        self._session = session
        self._redis = redis_client

    @abstractmethod
    async def acquire(self, user_hint: str | None = None) -> CheckoutContext:
        """借出一个可用账号（含加锁），返回统一的 CheckoutContext。

        Raises:
            NoAvailableAccountError: 无可用账号时抛出（子类可使用各自的具体异常）
        """

    @abstractmethod
    async def report_success(self, pool_id: int, **kwargs: Any) -> None:
        """上报成功调用。"""

    @abstractmethod
    async def report_failure(self, pool_id: int, error: str | None = None, **kwargs: Any) -> None:
        """上报失败调用。"""

    @abstractmethod
    async def report_rate_limit(self, pool_id: int, **kwargs: Any) -> None:
        """上报 rate limit。"""

    @abstractmethod
    async def get_pool_stats(self) -> dict[str, Any]:
        """返回平台账号池统计。"""


# =============================================================================
# 平台注册中心
# =============================================================================

_REGISTRY: dict[str, type[BasePoolManager]] = {}


def register_pool_manager(platform_key: str) -> Callable[[type[BasePoolManager]], type[BasePoolManager]]:
    """装饰器：将 PoolManager 实现注册到全局注册表。

    Usage:
        @register_pool_manager("cursor")
        class CursorPoolManagerAdapter(BasePoolManager):
            ...
    """

    def decorator(cls: type[BasePoolManager]) -> type[BasePoolManager]:
        cls.platform_key = platform_key
        _REGISTRY[platform_key] = cls
        return cls

    return decorator


def get_pool_manager(
    platform_key: str,
    session: AsyncSession,
    redis_client: redis.Redis,
) -> BasePoolManager:
    """根据 platform_key 获取对应平台的 PoolManager 实例。

    Raises:
        KeyError: 平台未注册
    """
    if platform_key not in _REGISTRY:
        raise KeyError(
            f"Platform '{platform_key}' is not registered. "
            f"Available: {sorted(_REGISTRY.keys())}"
        )
    return _REGISTRY[platform_key](session=session, redis_client=redis_client)


def list_registered_platforms() -> list[str]:
    """列出所有已注册平台。"""
    return sorted(_REGISTRY.keys())
