"""Playwright 浏览器自动化基类 (策略模式抽象层).

所有平台自动化脚本均继承此类，享受统一的浏览器生命周期管理、
流量拦截、异常兜底和凭证提取能力。
"""

from __future__ import annotations

import base64
from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

from loguru import logger as _log
from playwright._impl._api_types import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import (
    Browser,
    BrowserContext,
    BrowserType,
    Page,
    Playwright,
    async_playwright,
)

from worker.bot.models import BrowserProfile

if TYPE_CHECKING:
    from worker.utils.logging import Logger

DEFAULT_LOGGER: Logger = _log


class BaseBot(ABC):
    """浏览器自动化抽象基类.

    使用方式 (子类实现):
        class CursorBot(BaseBot):
            async def _execute_flow(self) -> dict[str, Any]:
                await self.page.goto("https://cursor.com/signup")
                ...

        bot = CursorBot(
            email="test@example.com",
            password="...",
            profile=BrowserProfile(proxy_url="http://..."),
        )
        result = await bot.run()
    """

    # 平台标识 (子类覆盖)
    platform_key: ClassVar[str] = "unknown"

    def __init__(
        self,
        email: str,
        password: str,
        profile: BrowserProfile | None = None,
        *,
        logger: Logger | None = None,
        master_api_url: str = "",
        api_key: str = "",
        task_id: int = 0,
    ) -> None:
        """初始化 Bot 实例.

        Args:
            email: 注册邮箱
            password: 邮箱密码 (用于 IMAP 读取验证码)
            profile: 浏览器配置，如未提供则使用默认值
            logger: 日志记录器，默认使用 loguru
            master_api_url: Master API 地址（用于状态回调，可为空）
            api_key: API 密钥（用于状态回调，可为空）
            task_id: 任务 ID（用于状态回调，可为 0）
        """
        self.email = email
        self.password = password
        self.profile = profile or BrowserProfile()
        self._log: Logger = logger or DEFAULT_LOGGER
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._task_id = task_id
        # ── Master 回调参数 ─────────────────────────────────
        self._master_api_url = master_api_url
        self._api_key = api_key

    # ── 公共入口 ──────────────────────────────────────────

    async def run(self) -> dict[str, Any]:
        """启动 RPA 流程.

        Returns:
            执行结果字典，包含 credentials/cookies/local_storage/screenshot
        """
        self._task_id = int(self._task_id or 0)
        try:
            await self._setup()
            await self._register_routes()
            await self._execute_flow()
            return await self._extract_credentials()
        except PlaywrightTimeoutError:
            await self._handle_crash("Playwright timeout")
            raise
        except Exception as e:
            await self._handle_crash(str(e))
            raise
        finally:
            await self._teardown()

    # ── 生命周期钩子 ─────────────────────────────────────

    async def _setup(self) -> None:
        """初始化 Playwright + 启动浏览器 + 创建上下文."""
        self._pw = await async_playwright().start()
        self._log.info(f"[{self.platform_key}] Launching browser...")

        browser_type: BrowserType = getattr(self._pw, self._browser_type_name())
        launch_opts = self._build_launch_args()
        self._browser = await browser_type.launch(**launch_opts)
        self._log.info(f"[{self.platform_key}] Browser launched.")

        self._context = await self._browser.new_context(
            **self._build_context_args()
        )
        self._page = await self._context.new_page()
        self._log.info(f"[{self.platform_key}] Context created, page ready.")

    async def _register_routes(self) -> None:
        """注册流量拦截器，丢弃图片/媒体/字体等非必要资源.

        使用 RequestInterceptor 实现可配置的请求拦截，
        支持动态添加/删除规则以及预设切换。
        """
        if not self.profile:
            return

        interceptor = self.profile.build_interceptor()
        await interceptor.register(self.page)
        self._log.info(
            f"[{self.platform_key}] RequestInterceptor registered with "
            f"preset='{self.profile.interceptor_preset or 'legacy'}', "
            f"rules_count={len(interceptor.list_rules())}"
        )

    async def _teardown(self) -> None:
        """清理所有 Playwright 资源."""
        if self._page:
            await self._page.close()
            self._page = None
        if self._context:
            await self._context.close()
            self._context = None
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None
        self._log.info(f"[{self.platform_key}] Browser resources cleaned up.")

    async def _handle_crash(self, reason: str) -> None:
        """崩溃时截图并上报 Master."""
        screenshot_base64: str | None = None
        if self._page:
            try:
                screenshot_bytes = await self._page.screenshot(
                    full_page=True, type="png"
                )
                screenshot_base64 = base64.b64encode(screenshot_bytes).decode()
                self._log.error(
                    f"[{self.platform_key}] CRASH {reason} | screenshot_base64={screenshot_base64[:64]}..."
                )
            except Exception as exc:
                self._log.error(f"Screenshot failed: {exc}")
        else:
            self._log.error(f"[{self.platform_key}] CRASH: {reason}")

        # ── 崩溃上报 Master ─────────────────────────────────
        await self._report_status(
            status="CRASHED",
            error_message=reason,
            screenshot_base64=screenshot_base64,
            step_detail=f"Crash in {self.platform_key} registration flow",
        )

    async def _report_status(
        self,
        status: str,
        sub_status: str | None = None,
        credentials: dict | None = None,
        card_info: dict | None = None,
        screenshot_base64: str | None = None,
        error_message: str | None = None,
        step_detail: str | None = None,
    ) -> None:
        """上报状态到 Master 回调接口.

        Args:
            status: 任务状态 (REGISTERING / WAITING_CODE / SUCCESS / FAILED / CRASHED 等)
            sub_status: 子状态 (BINDING_CARD / CARD_BOUND / CARD_REJECTED 等)
            credentials: 提取到的凭证字典
            card_info: 绑卡信息 (card_bin / last_four)
            screenshot_base64: 截图 Base64
            error_message: 错误信息
            step_detail: 步骤描述
        """
        if not self._master_api_url or not self._api_key or not self._task_id:
            self._log.debug(
                f"[{self.platform_key}] Master callback skipped (no API URL / key / task_id)"
            )
            return

        import httpx

        callback_url = (
            f"{self._master_api_url}/internal/task/{self._task_id}/callback"
        )
        payload = {
            "status": status,
            "sub_status": sub_status,
            "credentials": credentials,
            "card_info": card_info,
            "screenshot_base64": screenshot_base64,
            "error_message": error_message,
            "step_detail": step_detail,
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    callback_url,
                    json=payload,
                    headers={"X-API-Key": self._api_key},
                )
                self._log.info(
                    f"[{self.platform_key}] Master callback: status={status} "
                    f"response={resp.status_code}"
                )
        except Exception as exc:
            self._log.warning(
                f"[{self.platform_key}] Master callback failed: {exc}"
            )

    # ── 抽象方法 (子类必须实现) ──────────────────────────

    @abstractmethod
    async def _execute_flow(self) -> None:
        """执行平台专属的注册流程.

        子类在此方法中:
            - 跳转到注册页
            - 填写表单
            - 处理验证码
            - 读取邮件验证码
            - 激活权益等
        """

    @abstractmethod
    def _browser_type_name(self) -> str:
        """返回 Playwright 浏览器类型名称.

        返回值必须是 "chromium" | "firefox" | "webkit" 之一。
        """

    # ── 可选覆盖钩子 ─────────────────────────────────────

    async def _extract_credentials(self) -> dict[str, Any]:
        """提取凭证.

        默认实现提取 cookies + localStorage。
        子类可覆盖以添加 Bearer Token 等平台特有凭证。
        """
        if not self._page or not self._context:
            raise RuntimeError("Browser context not initialized.")

        cookies = await self._context.cookies()
        local_storage = await self._page.evaluate(
            "() => JSON.parse(JSON.stringify(localStorage))"
        )

        return {
            "platform_key": self.platform_key,
            "email": self.email,
            # Task 4: email_asset_id 由子类 Bot 在覆盖方法中补充
            "session_cookies": {c["name"]: c for c in cookies},
            "local_storage": local_storage,
            "captured_at": datetime.utcnow().isoformat(),
        }

    # ── 内部辅助 ─────────────────────────────────────────

    def _build_launch_args(self) -> dict[str, Any]:
        """构建 browser_type.launch() 参数."""
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
        ]
        # 无头模式 (Worker 容器内默认 Xvfb 提供虚拟显示)
        if not self.profile.has_proxy:
            args.append("--headless=new")
        return {
            "args": args,
            "headless": True,
        }

    def _build_context_args(self) -> dict[str, Any]:
        """构建 browser.new_context() 参数."""
        args: dict[str, Any] = {
            "viewport": {
                "width": self.profile.viewport_width,
                "height": self.profile.viewport_height,
            },
            "locale": self.profile.locale,
            "timezone_id": self.profile.timezone_id,
            "geolocation": (
                {"longitude": self.profile.geolocation_longitude,
                 "latitude": self.profile.geolocation_latitude}
                if self.profile.geolocation_latitude
                else None
            ),
            "user_agent": self.profile.user_agent or None,
        }

        # 代理认证
        if self.profile.has_proxy:
            proxy: dict[str, str] = {"server": self.profile.proxy_url}
            if self.profile.proxy_username:
                proxy["username"] = self.profile.proxy_username
                proxy["password"] = self.profile.proxy_password
            args["proxy"] = proxy  # type: ignore[arg-type]

        return args

    # ── 属性访问 ─────────────────────────────────────────

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Browser page not initialized. Call run() first.")
        return self._page

    @property
    def context(self) -> BrowserContext:
        if not self._context:
            raise RuntimeError("Browser context not initialized. Call run() first.")
        return self._context
