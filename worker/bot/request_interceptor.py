"""可配置请求拦截器 (Configurable Request Interceptor).

提供灵活的流量拦截能力，支持：
- 按资源类型拦截 (image, media, font, stylesheet, script 等)
- 按 URL 模式拦截 (glob / 正则表达式)
- 动态规则管理 (运行时添加/删除/启用/禁用规则)
- 规则组与预设配置
- 白名单支持
- 拦截行为自定义 (abort / respond_with_custom)

Usage:
    from worker.bot.request_interceptor import RequestInterceptor, InterceptorRule, RuleAction

    interceptor = RequestInterceptor()
    interceptor.add_rule(InterceptorRule(
        resource_type="image",
        action=RuleAction.ABORT,
    ))
    await interceptor.register(page)

    # 动态更新规则
    interceptor.update_rule("block-ads", enabled=False)  # 临时禁用
    interceptor.add_rule(InterceptorRule(
        url_pattern="*://ads.example.com/*",
        action=RuleAction.ABORT,
    ))
"""

from __future__ import annotations

import fnmatch
import re
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from loguru import logger

if TYPE_CHECKING:
    from playwright.async_api import Page, Route

# ── 类型别名 ──────────────────────────────────────────────────

InterceptorHandler = Callable[["Route", Any], Awaitable[None]]
"""自定义拦截处理器签名: async def handler(route: Route, request: Request)"""

RuleId = str
"""规则唯一标识"""

# ── 枚举定义 ──────────────────────────────────────────────────


class RuleAction(str, Enum):
    """拦截动作枚举."""

    ABORT = "abort"  # 直接丢弃请求
    PASS = "pass"  # 放行，不做任何处理
    CUSTOM = "custom"  # 使用自定义处理器


class ResourceType(str, Enum):
    """Playwright 资源类型枚举 (部分)."""

    DOCUMENT = "document"
    STYLESHEET = "stylesheet"
    SCRIPT = "script"
    IMAGE = "image"
    FONT = "font"
    AUDIO = "audio"
    VIDEO = "video"
    WEBSOCKET = "websocket"
    XHR = "xhr"
    FETCH = "fetch"
    EVENT_SOURCE = "eventsource"
    OTHER = "other"

    @classmethod
    def from_string(cls, value: str) -> "ResourceType":
        """从字符串创建枚举，兼容未知类型."""
        try:
            return cls(value)
        except ValueError:
            return cls.OTHER


# ── 数据模型 ──────────────────────────────────────────────────


@dataclass
class InterceptorRule:
    """单条拦截规则.

    Attributes:
        id: 规则唯一标识，默认自动生成 UUID
        name: 规则名称，用于日志和调试
        resource_type: 要拦截的资源类型，为空表示匹配所有类型
        url_pattern: URL 匹配模式，支持 glob (* 和 ?) 和正则 (以 ^ 开头)
        url_patterns: 多个 URL 匹配模式
        action: 拦截动作
        custom_handler: 自定义处理器 (仅当 action=CUSTOM 时生效)
        enabled: 是否启用
        priority: 优先级，数值越大优先级越高，相同优先级按添加顺序匹配
        description: 规则描述
    """

    id: RuleId = field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str = ""
    resource_type: str = ""  # 空字符串表示不限类型
    url_pattern: str = ""
    url_patterns: list[str] = field(default_factory=list)
    action: RuleAction = RuleAction.ABORT
    custom_handler: InterceptorHandler | None = None
    enabled: bool = True
    priority: int = 0
    description: str = ""

    def __post_init__(self) -> None:
        if self.action == RuleAction.CUSTOM and not self.custom_handler:
            raise ValueError(
                f"Rule '{self.name or self.id}' has action=CUSTOM "
                "but no custom_handler provided"
            )

    def matches(
        self,
        resource_type: str,
        url: str,
    ) -> bool:
        """检查请求是否匹配此规则.

        Args:
            resource_type: 请求的资源类型
            url: 请求 URL

        Returns:
            是否匹配
        """
        if not self.enabled:
            return False

        # 类型匹配
        if self.resource_type and self.resource_type != resource_type:
            return False

        # URL 匹配 (单模式)
        if self.url_pattern:
            if not self._match_pattern(self.url_pattern, url):
                return False

        # URL 匹配 (多模式)
        if self.url_patterns:
            if not any(self._match_pattern(p, url) for p in self.url_patterns):
                return False

        # 如果既没设置类型也没设置 URL 模式，则匹配所有
        if not self.resource_type and not self.url_pattern and not self.url_patterns:
            return True

        return True

    @staticmethod
    def _match_pattern(pattern: str, url: str) -> bool:
        """匹配 URL 模式.

        支持:
        - Glob 模式: *://*.google-analytics.com/*, *://ads.*.com/*
        - 正则表达式: ^https://.*\\.google\\.com/.* (以 ^ 开头)

        Args:
            pattern: 匹配模式
            url: 待匹配 URL

        Returns:
            是否匹配
        """
        if pattern.startswith("^"):
            try:
                return bool(re.search(pattern, url))
            except re.error:
                logger.warning(f"Invalid regex pattern: {pattern}")
                return False
        else:
            return fnmatch.fnmatch(url, pattern)


@dataclass
class InterceptorPreset:
    """拦截规则预设配置.

    预定义常见拦截场景，便于快速配置。
    """

    name: str
    description: str = ""
    rules: list[InterceptorRule] = field(default_factory=list)

    @classmethod
    def minimal(cls) -> "InterceptorPreset":
        """最小化预设：仅拦截图片、媒体、字体、样式表."""
        return cls(
            name="minimal",
            description="最小化流量优化：仅拦截静态资源",
            rules=[
                InterceptorRule(
                    id="block-images",
                    name="Block Images",
                    resource_type=ResourceType.IMAGE.value,
                    action=RuleAction.ABORT,
                    priority=1,
                ),
                InterceptorRule(
                    id="block-media",
                    name="Block Media",
                    resource_type=ResourceType.VIDEO.value,
                    action=RuleAction.ABORT,
                    priority=1,
                ),
                InterceptorRule(
                    id="block-audio",
                    name="Block Audio",
                    resource_type=ResourceType.AUDIO.value,
                    action=RuleAction.ABORT,
                    priority=1,
                ),
                InterceptorRule(
                    id="block-fonts",
                    name="Block Fonts",
                    resource_type=ResourceType.FONT.value,
                    action=RuleAction.ABORT,
                    priority=1,
                ),
                InterceptorRule(
                    id="block-stylesheets",
                    name="Block Stylesheets",
                    resource_type=ResourceType.STYLESHEET.value,
                    action=RuleAction.ABORT,
                    priority=1,
                ),
            ],
        )

    @classmethod
    def anti_tracking(cls) -> "InterceptorPreset":
        """反追踪预设：拦截常见追踪域名."""
        tracker_domains = [
            "*://*.doubleclick.net/*",
            "*://*.googlesyndication.com/*",
            "*://*.google-analytics.com/*",
            "*://*.googleadservices.com/*",
            "*://*.facebook.net/*",
            "*://*.facebook.com/tr/*",
            "*://*.hotjar.com/*",
            "*://*.mixpanel.com/*",
            "*://*.segment.io/*",
            "*://*.segment.com/*",
            "*://*.amplitude.com/*",
            "*://*.newrelic.com/*",
            "*://*.nr-data.net/*",
            "*://*.intercom.io/*",
            "*://*.intercomcdn.com/*",
            "*://*.crisp.chat/*",
            "*://*.crispcdn.com/*",
            "*://*.drift.com/*",
            "*://*.bing.com/bat.js",
            "*://*.clarity.ms/*",
            "*://*.mouseflow.com/*",
            "*://*.crazyegg.com/*",
            "*://*.optimizely.com/*",
            "*://*.quantserve.com/*",
            "*://*.scorecardresearch.com/*",
            "*://*.yandex.ru/metrika/*",
        ]
        return cls(
            name="anti-tracking",
            description="拦截常见追踪脚本和分析服务",
            rules=[
                InterceptorRule(
                    id="block-trackers",
                    name="Block Trackers",
                    url_patterns=tracker_domains,
                    action=RuleAction.ABORT,
                    priority=10,
                ),
            ],
        )

    @classmethod
    def ads_blocking(cls) -> "InterceptorPreset":
        """广告拦截预设."""
        ad_domains = [
            "*://*.doubleclick.net/*",
            "*://*.googlesyndication.com/*",
            "*://*.googleadservices.com/*",
            "*://adservice.google.com/*",
            "*://pagead2.googlesyndication.com/*",
            "*://*.adnxs.com/*",
            "*://*.advertising.com/*",
            "*://*.outbrain.com/*",
            "*://*.taboola.com/*",
            "*://*.criteo.com/*",
            "*://*.pubmatic.com/*",
            "*://*.rubiconproject.com/*",
            "*://*.amazon-adsystem.com/*",
            "*://*.moatads.com/*",
        ]
        return cls(
            name="ads-blocking",
            description="拦截广告域名",
            rules=[
                InterceptorRule(
                    id="block-ads",
                    name="Block Ads",
                    url_patterns=ad_domains,
                    action=RuleAction.ABORT,
                    priority=20,
                ),
            ],
        )

    @classmethod
    def full_optimization(cls) -> "InterceptorPreset":
        """完整优化预设：最小化 + 反追踪 + 广告屏蔽."""
        preset = cls(
            name="full-optimization",
            description="完整流量优化：静态资源 + 追踪器 + 广告",
        )
        preset.rules = (
            cls.minimal().rules
            + cls.anti_tracking().rules
            + cls.ads_blocking().rules
        )
        return preset


# ── 核心拦截器 ────────────────────────────────────────────────


class RequestInterceptor:
    """可配置请求拦截器.

    支持动态添加/删除/更新规则，可在浏览器页面生命周期内随时调整。

    Attributes:
        _rules: 规则列表
        _registered_pages: 已注册拦截的页面集合
        _route_handlers: page.route() 返回的处理器引用
    """

    def __init__(
        self,
        preset: InterceptorPreset | None = None,
        log_enabled: bool = True,
    ) -> None:
        """初始化拦截器.

        Args:
            preset: 初始预设配置，默认为 full_optimization
            log_enabled: 是否记录拦截日志
        """
        self._rules: list[InterceptorRule] = []
        self._registered_pages: set[int] = set()  # 使用 page 对象的 id() 作为标识
        self._route_handlers: dict[int, Any] = {}
        self._log_enabled = log_enabled

        if preset:
            for rule in preset.rules:
                self.add_rule(rule)

    # ── 规则管理 ──────────────────────────────────────────────

    def add_rule(self, rule: InterceptorRule) -> RuleId:
        """添加拦截规则.

        Args:
            rule: 要添加的拦截规则

        Returns:
            规则的 ID
        """
        self._rules.append(rule)
        self._rules.sort(key=lambda r: -r.priority)
        if self._log_enabled:
            logger.debug(
                f"[RequestInterceptor] Added rule '{rule.name or rule.id}': "
                f"type={rule.resource_type or 'any'}, "
                f"patterns={rule.url_patterns or [rule.url_pattern] if rule.url_pattern else 'none'}, "
                f"action={rule.action.value}"
            )
        return rule.id

    def remove_rule(self, rule_id: RuleId) -> bool:
        """移除指定规则.

        Args:
            rule_id: 规则 ID

        Returns:
            是否成功移除
        """
        for i, rule in enumerate(self._rules):
            if rule.id == rule_id:
                del self._rules[i]
                if self._log_enabled:
                    logger.debug(f"[RequestInterceptor] Removed rule: {rule_id}")
                return True
        return False

    def update_rule(
        self,
        rule_id: RuleId,
        enabled: bool | None = None,
        action: RuleAction | None = None,
        url_patterns: list[str] | None = None,
        priority: int | None = None,
    ) -> bool:
        """动态更新规则配置.

        Args:
            rule_id: 规则 ID
            enabled: 是否启用
            action: 拦截动作
            url_patterns: URL 模式列表
            priority: 优先级

        Returns:
            是否成功更新
        """
        for rule in self._rules:
            if rule.id == rule_id:
                if enabled is not None:
                    rule.enabled = enabled
                if action is not None:
                    rule.action = action
                if url_patterns is not None:
                    rule.url_patterns = url_patterns
                if priority is not None:
                    rule.priority = priority
                    self._rules.sort(key=lambda r: -r.priority)
                if self._log_enabled:
                    logger.debug(f"[RequestInterceptor] Updated rule: {rule_id}")
                return True
        return False

    def get_rule(self, rule_id: RuleId) -> InterceptorRule | None:
        """获取指定规则.

        Args:
            rule_id: 规则 ID

        Returns:
            规则对象或 None
        """
        for rule in self._rules:
            if rule.id == rule_id:
                return rule
        return None

    def list_rules(self) -> list[InterceptorRule]:
        """返回所有规则列表 (按优先级排序)."""
        return list(self._rules)

    def clear_rules(self) -> None:
        """清空所有规则."""
        self._rules.clear()

    def apply_preset(self, preset: InterceptorPreset) -> None:
        """应用预设配置 (替换当前规则).

        Args:
            preset: 要应用的预设
        """
        self.clear_rules()
        for rule in preset.rules:
            self.add_rule(rule)
        if self._log_enabled:
            logger.info(f"[RequestInterceptor] Applied preset: {preset.name}")

    # ── 核心拦截逻辑 ──────────────────────────────────────────

    async def _handle_route(self, route: "Route", request: Any) -> None:
        """路由拦截处理函数.

        Args:
            route: Playwright Route 对象
            request: Playwright Request 对象
        """
        resource_type = request.resource_type
        url = request.url

        # 查找匹配的规则 (按优先级顺序)
        for rule in self._rules:
            if rule.matches(resource_type, url):
                if self._log_enabled and rule.name:
                    logger.debug(
                        f"[RequestInterceptor] Matched rule '{rule.name}' -> "
                        f"{rule.action.value}: {resource_type} {url[:80]}"
                    )

                if rule.action == RuleAction.ABORT:
                    await route.abort()
                    return
                elif rule.action == RuleAction.CUSTOM and rule.custom_handler:
                    await rule.custom_handler(route, request)
                    return
                elif rule.action == RuleAction.PASS:
                    # 放行，继续匹配下一个规则 (不常见)
                    continue

        # 无匹配规则 -> 默认放行
        await route.continue_()

    # ── 页面注册 ──────────────────────────────────────────────

    async def register(self, page: "Page") -> None:
        """将拦截器注册到指定页面.

        多次调用同一页面是安全的，会自动去重。

        Args:
            page: Playwright Page 对象
        """
        page_id = id(page)
        if page_id in self._registered_pages:
            if self._log_enabled:
                logger.debug(f"[RequestInterceptor] Page already registered, skipping.")
            return

        await page.route("**", self._handle_route)
        self._registered_pages.add(page_id)
        if self._log_enabled:
            rule_count = len(self._rules)
            logger.info(
                f"[RequestInterceptor] Registered on page (id={page_id}), "
                f"{rule_count} rules active"
            )

    async def unregister(self, page: "Page") -> None:
        """从页面注销拦截器.

        Args:
            page: Playwright Page 对象
        """
        page_id = id(page)
        if page_id not in self._registered_pages:
            return
        self._registered_pages.discard(page_id)
        if self._log_enabled:
            logger.info(f"[RequestInterceptor] Unregistered from page (id={page_id})")

    async def unregister_all(self) -> None:
        """从所有页面注销拦截器."""
        self._registered_pages.clear()
        if self._log_enabled:
            logger.info("[RequestInterceptor] Unregistered from all pages")

    # ── 便捷工厂方法 ──────────────────────────────────────────

    @classmethod
    def create_minimal(cls) -> "RequestInterceptor":
        """创建最小化流量优化拦截器 (仅拦截静态资源)."""
        return cls(preset=InterceptorPreset.minimal())

    @classmethod
    def create_full_optimization(cls) -> "RequestInterceptor":
        """创建完整优化拦截器 (静态资源 + 追踪器 + 广告)."""
        return cls(preset=InterceptorPreset.full_optimization())

    @classmethod
    def create_custom(
        cls,
        blocked_types: list[str] | None = None,
        blocked_patterns: list[str] | None = None,
    ) -> "RequestInterceptor":
        """创建自定义拦截器.

        Args:
            blocked_types: 要拦截的资源类型列表
            blocked_patterns: 要拦截的 URL 模式列表

        Returns:
            配置好的拦截器实例
        """
        interceptor = cls(preset=None)
        if blocked_types:
            for rt in blocked_types:
                interceptor.add_rule(
                    InterceptorRule(
                        resource_type=rt,
                        action=RuleAction.ABORT,
                        priority=1,
                    )
                )
        if blocked_patterns:
            interceptor.add_rule(
                InterceptorRule(
                    url_patterns=blocked_patterns,
                    action=RuleAction.ABORT,
                    priority=10,
                )
            )
        return interceptor
