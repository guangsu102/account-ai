"""平台账号池管理器适配器.

将现有的 CursorPoolManager 和 WindsurfPoolManager 适配到统一的 BasePoolManager 接口。
通过 @register_pool_manager 装饰器自动注册到全局注册中心。
"""

from __future__ import annotations

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession

from master.core.logging import log
from master.services.base_pool_manager import (
    BasePoolManager,
    CheckoutContext,
    register_pool_manager,
)
from master.services.cursor_pool_manager import CursorPoolManager
from master.services.cursor_select_strategy import (
    AccountLock,
    NoAvailableAccountError,
)
from master.services.windsurf_pool_manager import (
    WindsurfPoolManager,
    NoWindsurfAccountError,
    WindsurfAccountLock,
)


# =============================================================================
# Cursor 适配器
# =============================================================================


@register_pool_manager("cursor")
class CursorPoolManagerAdapter(BasePoolManager):
    """Cursor 平台账号池管理器适配器."""

    def __init__(self, session: AsyncSession, redis_client: redis.Redis) -> None:
        super().__init__(session, redis_client)
        self._manager = CursorPoolManager(session=session, redis_client=redis_client)

    async def acquire(self, user_hint: str | None = None) -> CheckoutContext:
        """借出 Cursor 账号（含 machine_id）."""
        try:
            pool, lock = await self._manager.select_account(user_id=user_hint)
        except NoAvailableAccountError as exc:
            log.warning(f"[CursorAdapter] No available account: {exc}")
            raise

        # 构建凭据
        credentials = {
            "access_token": pool.account.access_token,
            "machine_id": pool.machine_id,
        }

        # 提取代理和指纹
        proxy_endpoint = getattr(pool, "registration_proxy_endpoint", None)
        user_agent = getattr(pool, "registration_user_agent", None)

        # 构建完整指纹字典
        fingerprint = self._build_fingerprint_dict(pool)

        # 定义锁释放回调
        async def release_lock() -> None:
            if isinstance(lock, AccountLock):
                await lock.release()

        return CheckoutContext(
            pool_id=pool.id,
            account_id=pool.account_id,
            credentials=credentials,
            proxy_endpoint=proxy_endpoint,
            user_agent=user_agent,
            fingerprint=fingerprint,
            release=release_lock,
        )

    def _build_fingerprint_dict(self, pool: object) -> dict | None:
        """从 pool 记录提取完整指纹字典."""
        import json

        fp: dict = {}

        # 基础字段
        if ua := getattr(pool, "registration_user_agent", None):
            fp["user_agent"] = ua
        if lang := getattr(pool, "registration_language", None):
            fp["language"] = lang
        if plat := getattr(pool, "registration_platform", None):
            fp["platform"] = plat
        if vp := getattr(pool, "registration_viewport", None):
            fp["viewport"] = vp
        if sr := getattr(pool, "registration_screen_resolution", None):
            fp["screen_resolution"] = sr
        if tz := getattr(pool, "registration_timezone", None):
            fp["timezone"] = tz

        # WebGL
        if wv := getattr(pool, "registration_webgl_vendor", None):
            fp["webgl_vendor"] = wv
        if wr := getattr(pool, "registration_webgl_renderer", None):
            fp["webgl_renderer"] = wr
        if canvas := getattr(pool, "registration_canvas_fingerprint", None):
            fp["canvas_fingerprint"] = canvas

        # 硬件
        if hw := getattr(pool, "registration_hardware_concurrency", None):
            fp["hardware_concurrency"] = hw
        if mem := getattr(pool, "registration_device_memory", None):
            fp["device_memory"] = mem

        # 字体/插件（JSON 字符串）
        if fonts_raw := getattr(pool, "registration_fonts", None):
            try:
                fp["fonts"] = json.loads(fonts_raw) if isinstance(fonts_raw, str) else fonts_raw
            except Exception:
                pass
        if plugins_raw := getattr(pool, "registration_plugins", None):
            try:
                fp["plugins"] = json.loads(plugins_raw) if isinstance(plugins_raw, str) else plugins_raw
            except Exception:
                pass

        # Cursor 专属
        if machine_id := getattr(pool, "machine_id", None):
            fp["platform_specific"] = {
                "machine_id": machine_id,
                "cursor_client_version": "0.48.0",
            }

        return fp if fp else None

    async def report_success(self, pool_id: int, **kwargs) -> None:
        """上报成功."""
        spent_cents = kwargs.get("spent_cents", 0)
        await self._manager.report_success(pool_id, spent_cents=spent_cents)

    async def report_failure(self, pool_id: int, error: str | None = None, **kwargs) -> None:
        """上报失败."""
        is_rate_limit = kwargs.get("is_rate_limit", False)
        await self._manager.report_failure(pool_id, error=error, is_rate_limit=is_rate_limit)

    async def report_rate_limit(self, pool_id: int, **kwargs) -> None:
        """上报 rate limit."""
        retry_after = kwargs.get("retry_after_seconds", 300)
        await self._manager.report_rate_limit(pool_id, retry_after_seconds=retry_after)

    async def get_pool_stats(self) -> dict:
        """返回池统计."""
        return await self._manager.get_pool_stats()


# =============================================================================
# Windsurf 适配器
# =============================================================================


@register_pool_manager("windsurf")
class WindsurfPoolManagerAdapter(BasePoolManager):
    """Windsurf 平台账号池管理器适配器."""

    def __init__(self, session: AsyncSession, redis_client: redis.Redis) -> None:
        super().__init__(session, redis_client)
        self._manager = WindsurfPoolManager(session=session, redis_client=redis_client)

    async def acquire(self, user_hint: str | None = None) -> CheckoutContext:
        """借出 Windsurf 账号（仅 access_token，无 machine_id）."""
        try:
            pool, lock, quota_tier = await self._manager.select_account()
        except NoWindsurfAccountError as exc:
            log.warning(f"[WindsurfAdapter] No available account: {exc}")
            raise

        # 构建凭据（Windsurf 只需 access_token）
        credentials = {
            "access_token": pool.account.access_token,
        }

        # 提取代理和指纹
        proxy_endpoint = getattr(pool, "registration_proxy_endpoint", None)
        user_agent = getattr(pool, "registration_user_agent", None)

        # Windsurf 暂无完整指纹字段，返回基础 UA
        fingerprint = {"user_agent": user_agent} if user_agent else None

        # 定义锁释放回调
        async def release_lock() -> None:
            if isinstance(lock, WindsurfAccountLock):
                await lock.release()

        return CheckoutContext(
            pool_id=pool.id,
            account_id=pool.account_id,
            credentials=credentials,
            proxy_endpoint=proxy_endpoint,
            user_agent=user_agent,
            fingerprint=fingerprint,
            release=release_lock,
            extra={"quota_tier": quota_tier},
        )

    async def report_success(self, pool_id: int, **kwargs) -> None:
        """上报成功."""
        tokens_used = kwargs.get("tokens_used", 0)
        await self._manager.report_success(pool_id, tokens_used=tokens_used)

    async def report_failure(self, pool_id: int, error: str | None = None, **kwargs) -> None:
        """上报失败."""
        tokens_used = kwargs.get("tokens_used", 0)
        await self._manager.report_failure(pool_id, reason=error, tokens_used=tokens_used)

    async def report_rate_limit(self, pool_id: int, **kwargs) -> None:
        """上报 rate limit."""
        is_quota_exhausted = kwargs.get("is_quota_exhausted", False)
        tokens_used = kwargs.get("tokens_used", 0)
        await self._manager.report_rate_limit(
            pool_id,
            is_quota_exhausted=is_quota_exhausted,
            tokens_used=tokens_used,
        )

    async def get_pool_stats(self) -> dict:
        """返回池统计."""
        return await self._manager.get_pool_stats()
