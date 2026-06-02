"""浏览器上下文配置模型."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from worker.bot.request_interceptor import (
    InterceptorPreset,
    InterceptorRule,
    RequestInterceptor,
    RuleAction,
)

if TYPE_CHECKING:
    from playwright.async_api import Page


@dataclass
class BrowserProfile:
    """单个浏览器实例的配置参数.

    封装所有与浏览器启动、代理、行为相关的参数。
    """

    # 代理配置
    proxy_url: str = ""
    proxy_username: str = ""
    proxy_password: str = ""

    # 浏览器指纹参数
    user_agent: str = ""
    viewport_width: int = 1280
    viewport_height: int = 800
    locale: str = "en-US"
    timezone_id: str = "America/New_York"
    geolocation_latitude: float = 0.0
    geolocation_longitude: float = 0.0

    # ── 流量拦截配置 ────────────────────────────────────────
    # 兼容旧 API: blocked_resource_types / blocked_url_patterns
    blocked_resource_types: list[str] = field(
        default_factory=lambda: [
            "image",
            "media",
            "font",
            "stylesheet",
        ]
    )
    blocked_url_patterns: list[str] = field(
        default_factory=lambda: [
            "*://*.doubleclick.net/*",
            "*://*.googlesyndication.com/*",
            "*://*.google-analytics.com/*",
            "*://*.facebook.net/*",
            "*://*.hotjar.com/*",
            "*://*.mixpanel.com/*",
            "*://*.segment.io/*",
            "*://*.amplitude.com/*",
        ]
    )

    # 新 API: 预设配置 (None = 使用 legacy 模式兼容旧代码)
    # 可选值: "minimal", "anti-tracking", "ads-blocking", "full-optimization"
    interceptor_preset: str | None = "full-optimization"
    # 平台特定额外规则 (追加到预设上)
    extra_blocked_patterns: list[str] = field(default_factory=list)
    extra_blocked_types: list[str] = field(default_factory=list)

    # ── 平台特定额外配置 ──────────────────────────────────────
    extra: dict[str, Any] = field(default_factory=dict)

    # ── IMAP 邮件接码参数 (Phase 3: 从 PlatformConfig 动态读取) ──
    mail_sender: str = ""
    mail_keyword: str = ""
    promo_code: str = ""
    upgrade_strategy: str = "NONE"

    # ── 运行时状态 ──────────────────────────────────────────
    _interceptor: RequestInterceptor | None = field(default=None, repr=False)

    @property
    def has_proxy(self) -> bool:
        return bool(self.proxy_url)

    def build_interceptor(self) -> RequestInterceptor:
        """构建请求拦截器实例.

        优先使用新 API (interceptor_preset)，降级使用 legacy
        blocked_resource_types / blocked_url_patterns 兼容旧代码。

        Returns:
            配置好的 RequestInterceptor 实例
        """
        if self._interceptor is not None:
            return self._interceptor

        if self.interceptor_preset:
            preset_map = {
                "minimal": InterceptorPreset.minimal,
                "anti-tracking": InterceptorPreset.anti_tracking,
                "ads-blocking": InterceptorPreset.ads_blocking,
                "full-optimization": InterceptorPreset.full_optimization,
            }
            preset_fn = preset_map.get(self.interceptor_preset)
            if preset_fn:
                preset = preset_fn()
            else:
                preset = InterceptorPreset.full_optimization()
        else:
            # Legacy 兼容模式：从旧字段构建规则
            preset = InterceptorPreset(
                name="legacy-compat",
                description="Built from blocked_resource_types / blocked_url_patterns",
                rules=[],
            )
            for rt in self.blocked_resource_types:
                preset.rules.append(
                    InterceptorRule(
                        resource_type=rt,
                        action=RuleAction.ABORT,
                        priority=1,
                    )
                )
            if self.blocked_url_patterns:
                preset.rules.append(
                    InterceptorRule(
                        url_patterns=list(self.blocked_url_patterns),
                        action=RuleAction.ABORT,
                        priority=10,
                    )
                )

        # 追加额外规则
        self._interceptor = RequestInterceptor(preset=preset)
        for pattern in self.extra_blocked_patterns:
            self._interceptor.add_rule(
                InterceptorRule(
                    url_pattern=pattern,
                    action=RuleAction.ABORT,
                    priority=15,
                )
            )
        for rt in self.extra_blocked_types:
            self._interceptor.add_rule(
                InterceptorRule(
                    resource_type=rt,
                    action=RuleAction.ABORT,
                    priority=5,
                )
            )

        return self._interceptor

    async def register_interceptor(self, page: "Page") -> None:
        """在指定页面上注册拦截器.

        便捷封装，等价于 self.build_interceptor().register(page)。

        Args:
            page: Playwright Page 对象
        """
        interceptor = self.build_interceptor()
        await interceptor.register(page)
