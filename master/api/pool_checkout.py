"""账号池 Checkout/Checkin API.

供渠道服务调用，动态借用账号凭据。
内部接口，通过 X-Internal-Secret header 认证。
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlparse

import redis.asyncio as aioredis
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from master.api.dependencies import DbSession, get_redis
from master.core.config import settings
from master.core.logging import log
from master.models.platform_config import PlatformConfig
from master.models.enums import PlatformStatus

router = APIRouter()

# 租约 TTL（秒）
LEASE_TTL_SECONDS = 300  # 5 分钟


# =============================================================================
# Pydantic 模型
# =============================================================================


class CheckoutRequest(BaseModel):
    """Checkout 请求体."""

    platform: str  # "cursor" | "windsurf" | 任意已注册平台
    request_id: str  # 幂等键，同一 request_id 返回相同结果
    user_hint: str | None = None  # 可选，用于会话亲和性（Cursor）


class ProxyInfo(BaseModel):
    """代理信息."""

    endpoint: str | None = None  # 完整 URL: socks5://host:port 或 http://host:port
    username: str | None = None
    password: str | None = None
    protocol: str | None = None  # socks5 | http | https


class FingerprintInfo(BaseModel):
    """设备指纹信息（注册时采集，用于保持一致性）."""

    # 浏览器层
    user_agent: str | None = None
    accept_language: str | None = None
    language: str | None = None
    platform: str | None = None  # Win32 | MacIntel | Linux x86_64
    viewport: str | None = None  # "1920x1080"
    screen_resolution: str | None = None
    screen_color_depth: int | None = None
    timezone: str | None = None
    timezone_offset: int | None = None

    # 硬件层
    hardware_concurrency: int | None = None
    device_memory: int | None = None
    max_touch_points: int | None = None

    # WebGL/Canvas 指纹
    webgl_vendor: str | None = None
    webgl_renderer: str | None = None
    canvas_fingerprint: str | None = None
    audio_fingerprint: str | None = None

    # 字体与插件（JSON 编码字符串）
    fonts: list | None = None
    plugins: list | None = None

    # 平台专属字段（扩展性强）
    platform_specific: dict | None = None  # Cursor: {device_id, cursor_client_version}


class CheckoutResponse(BaseModel):
    """Checkout 响应体."""

    lease_id: str
    platform: str
    account_id: int
    pool_id: int
    credentials: dict  # {access_token, machine_id(Cursor专有), ...}
    proxy: ProxyInfo | None = None
    fingerprint: FingerprintInfo | None = None
    expires_in: int


class CheckinRequest(BaseModel):
    """Checkin 请求体."""

    lease_id: str
    pool_id: int
    platform: str
    status: Literal["success", "failure", "rate_limit", "token_expired"]
    error_message: str | None = None
    tokens_used: int | None = None  # 供 Windsurf 配额追踪使用


class CheckinResponse(BaseModel):
    """Checkin 响应体."""

    code: int
    message: str


class PoolStatsResponse(BaseModel):
    """池状态响应体."""

    platform: str
    total: int
    available: int
    leased: int
    rate_limited: int
    exhausted: int


# =============================================================================
# 辅助函数
# =============================================================================


def _verify_internal_secret(secret: str | None) -> None:
    """验证内部调用密钥."""
    if not settings.internal_secret:
        # 未配置 internal_secret 时，允许所有内部请求（开发模式）
        log.warning("INTERNAL_SECRET not configured — internal API is unprotected!")
        return
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Internal-Secret header",
        )
    if secret != settings.internal_secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid internal secret",
        )


def _parse_proxy_endpoint(proxy_endpoint: str | None) -> ProxyInfo | None:
    """解析代理端点字符串为结构化 ProxyInfo.

    支持格式：
    - socks5://user:pass@host:port
    - http://user:pass@host:port
    - socks5://host:port （无认证）
    """
    if not proxy_endpoint:
        return None

    try:
        parsed = urlparse(proxy_endpoint)
        host_part = f"{parsed.hostname}:{parsed.port}" if parsed.port else parsed.hostname
        return ProxyInfo(
            endpoint=f"{parsed.scheme}://{host_part}",
            username=parsed.username,
            password=parsed.password,
            protocol=parsed.scheme,
        )
    except Exception as exc:
        log.warning(f"Failed to parse proxy endpoint '{proxy_endpoint}': {exc}")
        # 解析失败时原样返回
        return ProxyInfo(
            endpoint=proxy_endpoint,
            username=None,
            password=None,
            protocol=None,
        )


def _build_fingerprint_from_ctx(ctx: object) -> FingerprintInfo | None:
    """从 CheckoutContext 构建指纹信息（基于 fingerprint dict + user_agent）."""
    fp = getattr(ctx, "fingerprint", None) or {}
    user_agent = getattr(ctx, "user_agent", None) or fp.get("user_agent")

    if not user_agent and not fp:
        return None

    fonts = fp.get("fonts")
    if isinstance(fonts, str):
        try:
            fonts = json.loads(fonts)
        except Exception:
            fonts = None

    plugins = fp.get("plugins")
    if isinstance(plugins, str):
        try:
            plugins = json.loads(plugins)
        except Exception:
            plugins = None

    return FingerprintInfo(
        user_agent=user_agent,
        accept_language=fp.get("accept_language"),
        language=fp.get("language"),
        platform=fp.get("platform"),
        viewport=fp.get("viewport"),
        screen_resolution=fp.get("screen_resolution"),
        screen_color_depth=fp.get("screen_color_depth"),
        timezone=fp.get("timezone"),
        timezone_offset=fp.get("timezone_offset"),
        hardware_concurrency=fp.get("hardware_concurrency"),
        device_memory=fp.get("device_memory"),
        max_touch_points=fp.get("max_touch_points"),
        webgl_vendor=fp.get("webgl_vendor"),
        webgl_renderer=fp.get("webgl_renderer"),
        canvas_fingerprint=fp.get("canvas_fingerprint"),
        audio_fingerprint=fp.get("audio_fingerprint"),
        fonts=fonts,
        plugins=plugins,
        platform_specific=fp.get("platform_specific"),
    )


async def _get_redis_client() -> aioredis.Redis:
    """创建并返回 Redis 客户端（非依赖注入版本）."""
    from master.core.config import settings
    return aioredis.from_url(
        settings.redis.url,
        decode_responses=True,
        encoding="utf-8",
    )


# =============================================================================
# 路由处理器
# =============================================================================


@router.post("/pool/checkout", response_model=CheckoutResponse, tags=["Internal Pool"])
async def checkout_account(
    body: CheckoutRequest,
    db: DbSession,
    x_internal_secret: str | None = Header(default=None),
) -> CheckoutResponse:
    """从账号池借出一个账号.

    渠道服务调用此接口获取账号凭据（含指纹、代理信息）。
    每次请求动态取凭据，渠道服务无需持有任何账号信息。

    幂等设计：相同 request_id 返回相同结果（缓存 360 秒）。
    """
    _verify_internal_secret(x_internal_secret)

    redis_client = await _get_redis_client()
    try:
        # ── 幂等检查 ──────────────────────────────────────
        idempotent_key = f"pool:checkout:idempotent:{body.request_id}"
        cached_raw = await redis_client.get(idempotent_key)
        if cached_raw:
            log.debug(f"Checkout cache hit: request_id={body.request_id}")
            return CheckoutResponse(**json.loads(cached_raw))

        # ── 查询平台配置 ───────────────────────────────────
        result = await db.execute(
            select(PlatformConfig).where(
                PlatformConfig.platform_key == body.platform,
                PlatformConfig.status == PlatformStatus.ENABLED,
            )
        )
        platform_config = result.scalar_one_or_none()
        if not platform_config:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Platform '{body.platform}' not found or disabled",
            )

        # ── 动态加载池管理器 ───────────────────────────────
        from master.services.base_pool_manager import get_pool_manager

        try:
            pool_manager = get_pool_manager(
                body.platform,
                session=db,
                redis_client=redis_client,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Pool manager for platform '{body.platform}' not registered: {exc}",
            )

        # ── 借用账号（acquire 内部完成选号 + 加锁）───────────
        try:
            ctx = await pool_manager.acquire(user_hint=body.user_hint)
        except Exception as exc:
            log.warning(f"Checkout: no available account for {body.platform}: {exc}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"No available accounts for platform '{body.platform}': {exc}",
            )

        # ── 解析代理与指纹 ─────────────────────────────────
        proxy_info = _parse_proxy_endpoint(ctx.proxy_endpoint)
        fingerprint_info = _build_fingerprint_from_ctx(ctx)

        # ── 生成租约 ───────────────────────────────────────
        lease_id = secrets.token_urlsafe(32)
        lease_data = {
            "lease_id": lease_id,
            "platform": body.platform,
            "pool_id": ctx.pool_id,
            "account_id": ctx.account_id,
            "checked_out_at": datetime.now(UTC).isoformat(),
        }
        lease_key = f"pool:lease:{lease_id}"
        await redis_client.setex(
            lease_key,
            LEASE_TTL_SECONDS,
            json.dumps(lease_data),
        )

        # ── 构建并缓存响应 ─────────────────────────────────
        response = CheckoutResponse(
            lease_id=lease_id,
            platform=body.platform,
            account_id=ctx.account_id,
            pool_id=ctx.pool_id,
            credentials=ctx.credentials,
            proxy=proxy_info,
            fingerprint=fingerprint_info,
            expires_in=LEASE_TTL_SECONDS,
        )

        # 幂等缓存（TTL 稍长于租约，防止竞争）
        await redis_client.setex(
            idempotent_key,
            LEASE_TTL_SECONDS + 60,
            response.model_dump_json(),
        )

        log.info(
            f"Checkout OK: platform={body.platform}, pool_id={ctx.pool_id}, "
            f"lease_id={lease_id[:16]}..., "
            f"proxy={'yes' if proxy_info else 'no'}"
        )
        return response

    finally:
        await redis_client.aclose()


@router.post("/pool/checkin", response_model=CheckinResponse, tags=["Internal Pool"])
async def checkin_account(
    body: CheckinRequest,
    db: DbSession,
    x_internal_secret: str | None = Header(default=None),
) -> CheckinResponse:
    """归还账号并上报健康状态.

    渠道服务在请求处理完成（无论成功/失败）后必须调用此接口。
    """
    _verify_internal_secret(x_internal_secret)

    redis_client = await _get_redis_client()
    try:
        # ── 读取并验证租约 ─────────────────────────────────
        lease_key = f"pool:lease:{body.lease_id}"
        lease_raw = await redis_client.get(lease_key)
        if not lease_raw:
            # 租约已过期（TTL 自动删除）或已 checkin，返回 404
            log.warning(f"Checkin: lease {body.lease_id[:16]}... not found (expired or already checked in)")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Lease '{body.lease_id}' not found or already expired",
            )

        lease_data = json.loads(lease_raw)

        # 验证 pool_id 一致性
        if lease_data["pool_id"] != body.pool_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"pool_id mismatch: lease has {lease_data['pool_id']}, got {body.pool_id}",
            )

        # ── 加载池管理器（直接通过 platform_key 查询注册中心）─
        from master.services.base_pool_manager import get_pool_manager

        try:
            pool_manager = get_pool_manager(
                body.platform,
                session=db,
                redis_client=redis_client,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Pool manager for platform '{body.platform}' not registered: {exc}",
            )

        # ── 上报健康状态 ───────────────────────────────────
        tokens_used = body.tokens_used or 0

        if body.status == "success":
            await pool_manager.report_success(body.pool_id, tokens_used=tokens_used)
        elif body.status == "rate_limit":
            await pool_manager.report_rate_limit(body.pool_id)
        elif body.status in ("failure", "token_expired"):
            await pool_manager.report_failure(
                body.pool_id,
                error=body.error_message or body.status,
            )
        else:
            log.warning(f"Checkin: unknown status '{body.status}' for lease {body.lease_id[:16]}...")

        # ── 删除租约 ───────────────────────────────────────
        await redis_client.delete(lease_key)

        log.info(
            f"Checkin OK: platform={body.platform}, pool_id={body.pool_id}, "
            f"lease_id={body.lease_id[:16]}..., status={body.status}"
        )
        return CheckinResponse(code=0, message="OK")

    finally:
        await redis_client.aclose()


@router.get("/pool/stats", response_model=PoolStatsResponse, tags=["Internal Pool"])
async def get_pool_stats(
    platform: str,
    db: DbSession,
    x_internal_secret: str | None = Header(default=None),
) -> PoolStatsResponse:
    """查询账号池统计（供 New-API 健康检测）."""
    _verify_internal_secret(x_internal_secret)

    redis_client = await _get_redis_client()
    try:
        from master.services.base_pool_manager import get_pool_manager

        try:
            pool_manager = get_pool_manager(
                platform,
                session=db,
                redis_client=redis_client,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Platform '{platform}' not registered: {exc}",
            )

        stats = await pool_manager.get_pool_stats()

        # 统计当前活跃租约数（按平台过滤）
        lease_keys = await redis_client.keys("pool:lease:*")
        leased_count = 0
        for key in lease_keys:
            raw = await redis_client.get(key)
            if raw:
                try:
                    lease = json.loads(raw)
                    if lease.get("platform") == platform:
                        leased_count += 1
                except Exception:
                    pass

        healthy = stats.get("healthy", 0)
        available = max(0, healthy - leased_count)

        return PoolStatsResponse(
            platform=platform,
            total=stats.get("total", 0),
            available=available,
            leased=leased_count,
            rate_limited=stats.get("rate_limited", 0),
            exhausted=stats.get("exhausted", stats.get("quota_exhausted", 0)),
        )

    finally:
        await redis_client.aclose()
