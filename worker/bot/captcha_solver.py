"""Captcha solver orchestrator — CaptchaManager and shared utilities.

Usage:
    from worker.bot.captcha_solver import CaptchaManager, CaptchaConfig

    config = CaptchaConfig(
        captcha_type="turnstile",
        sitekey="0x4AAAAAA...",
        page_url="https://example.com/signup",
        provider="2captcha",
        api_key="your-api-key",
    )
    manager = CaptchaManager(page, config)
    token = await manager.solve()
    await manager.inject_token(token)
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import TYPE_CHECKING, Any

from loguru import logger as _log

from worker.bot.captcha_types import (
    CaptchaConfig,
    CaptchaSiteInfo,
    CaptchaToken,
    CaptchaType,
)

if TYPE_CHECKING:
    from playwright.async_api import Page

DEFAULT_LOGGER = _log

from worker.bot.captcha_providers import BaseCaptchaSolver, create_solver


# ── CaptchaManager ────────────────────────────────────────────────────────────


class CaptchaManager:
    """验证码统一调度器.

    负责:
    1. 从页面检测验证码类型和 sitekey
    2. 选择对应的打码平台适配器
    3. 提交识别任务并注入 token
    4. 等待验证通过

    支持的检测策略:
    - Turnstile: 查找 [data-sitekey], .cf-turnstile iframe
    - reCAPTCHA: 查找 .g-recaptcha, [data-sitekey]
    - hCaptcha: 查找 .h-captcha, [data-sitekey]
    """

    DETECTION_SELECTORS: dict[CaptchaType, list[str]] = {
        CaptchaType.TURNSTILE: [
            "[data-sitekey]",
            ".cf-turnstile",
            "iframe[src*='turnstile']",
        ],
        CaptchaType.RECAPTCHA_V2: [
            ".g-recaptcha",
            "[data-sitekey]:not([data-sitekey=''])",
            "iframe[src*='recaptcha']",
        ],
        CaptchaType.RECAPTCHA_V3: [
            "[data-sitekey]",
            "script[src*='recaptcha']",
        ],
        CaptchaType.HCAPTCHA: [
            ".h-captcha",
            "[data-sitekey]",
            "iframe[src*='hcaptcha']",
        ],
    }

    def __init__(
        self,
        page: "Page",
        config: CaptchaConfig,
        *,
        logger: Any | None = None,
    ) -> None:
        """初始化验证码调度器.

        Args:
            page: Playwright Page 对象
            config: 验证码配置 (可由 detect_from_page 补充)
            logger: 日志记录器
        """
        self._page = page
        self._config = config
        self._log = logger or DEFAULT_LOGGER
        self._solved_token: CaptchaToken | None = None

    async def detect_from_page(self) -> CaptchaSiteInfo:
        """从当前页面检测验证码信息.

        自动遍历所有已知选择器，识别验证码类型和 sitekey。

        Returns:
            检测到的站点信息
        """
        info = CaptchaSiteInfo()

        if await self._detect_turnstile(info):
            return info
        if await self._detect_recaptcha(info):
            return info
        if await self._detect_hcaptcha(info):
            return info

        self._log.debug("[CaptchaManager] No captcha detected on page.")
        return info

    async def _detect_turnstile(self, info: CaptchaSiteInfo) -> bool:
        try:
            sitekey_el = await self._page.query_selector("[data-sitekey]")
            if not sitekey_el:
                return False

            sitekey = await sitekey_el.get_attribute("data-sitekey") or ""
            iframe_el = await self._page.query_selector(
                "iframe[src*='turnstile'], .cf-turnstile iframe"
            )
            iframe_url = ""
            if iframe_el:
                iframe_url = await iframe_el.get_attribute("src") or ""

            info.captcha_type = CaptchaType.TURNSTILE
            info.sitekey = sitekey
            info.iframe_url = iframe_url
            info.element_selector = "[data-sitekey]"
            self._log.info(f"[CaptchaManager] Detected Turnstile, sitekey={sitekey[:16]}...")
            return True
        except Exception as exc:
            self._log.debug(f"[CaptchaManager] Turnstile detection error: {exc}")
            return False

    async def _detect_recaptcha(self, info: CaptchaSiteInfo) -> bool:
        try:
            recaptcha_el = await self._page.query_selector(".g-recaptcha")
            if not recaptcha_el:
                return False

            sitekey = await recaptcha_el.get_attribute("data-sitekey") or ""
            iframe_el = await self._page.query_selector(
                "iframe[src*='google.com/recaptcha']"
            )

            if not sitekey and iframe_el:
                iframe_url = await iframe_el.get_attribute("src") or ""
                match = re.search(r"k=([A-Za-z0-9_-]+)", iframe_url)
                if match:
                    sitekey = match.group(1)

            info.captcha_type = CaptchaType.RECAPTCHA_V2
            info.sitekey = sitekey
            info.element_selector = ".g-recaptcha"
            self._log.info(f"[CaptchaManager] Detected reCAPTCHA v2, sitekey={sitekey[:16]}...")
            return True
        except Exception as exc:
            self._log.debug(f"[CaptchaManager] reCAPTCHA detection error: {exc}")
            return False

    async def _detect_hcaptcha(self, info: CaptchaSiteInfo) -> bool:
        try:
            hcaptcha_el = await self._page.query_selector(".h-captcha")
            if not hcaptcha_el:
                return False

            sitekey = await hcaptcha_el.get_attribute("data-sitekey") or ""

            info.captcha_type = CaptchaType.HCAPTCHA
            info.sitekey = sitekey
            info.element_selector = ".h-captcha"
            self._log.info(f"[CaptchaManager] Detected hCaptcha, sitekey={sitekey[:16]}...")
            return True
        except Exception as exc:
            self._log.debug(f"[CaptchaManager] hCaptcha detection error: {exc}")
            return False

    async def solve(self) -> CaptchaToken | None:
        """执行验证码识别.

        Returns:
            识别成功的 token，或 None (无可用验证码或配置无效)
        """
        if self._config.captcha_type == CaptchaType.NONE:
            self._log.debug("[CaptchaManager] Captcha type is NONE, skipping.")
            return None

        if not self._config.api_key:
            self._log.warning("[CaptchaManager] No captcha API key, cannot solve.")
            return None

        if not self._config.sitekey:
            self._log.warning("[CaptchaManager] No sitekey provided, cannot solve.")
            return None

        self._log.info(
            f"[CaptchaManager] Solving {self._config.captcha_type} "
            f"with provider={self._config.provider}..."
        )

        async with create_solver(self._config) as solver:
            token = await solver.solve()
            self._solved_token = token
            return token

    async def inject_token(self, token: str | None = None) -> bool:
        """向页面注入验证码 token.

        根据 captcha_type 调用对应的注入策略。

        Args:
            token: 要注入的 token，为空则使用 solve() 缓存的 token

        Returns:
            是否注入成功
        """
        token = token or self._solved_token
        if not token:
            self._log.warning("[CaptchaManager] No token to inject.")
            return False

        captcha_type = self._config.captcha_type

        if captcha_type == CaptchaType.TURNSTILE:
            return await self._inject_turnstile(token)
        elif captcha_type in (CaptchaType.RECAPTCHA_V2, CaptchaType.RECAPTCHA_V3):
            return await self._inject_recaptcha(token)
        elif captcha_type == CaptchaType.HCAPTCHA:
            return await self._inject_hcaptcha(token)
        else:
            self._log.warning(f"[CaptchaManager] Unknown captcha type for injection: {captcha_type}")
            return False

    async def _inject_turnstile(self, token: str) -> bool:
        """注入 Turnstile token."""
        try:
            await self._page.evaluate(
                """
                (token) => {
                    const elements = document.querySelectorAll('[data-sitekey]');
                    elements.forEach(el => {
                        el.value = token;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    });

                    const iframes = document.querySelectorAll('iframe[src*="turnstile"]');
                    iframes.forEach(iframe => {
                        iframe.contentWindow?.postMessage({
                            type: 'turnstile.callback',
                            token: token
                        }, '*');
                    });

                    let input = document.querySelector('input[name="cf-turnstile-response"]');
                    if (!input) {
                        input = document.createElement('input');
                        input.type = 'hidden';
                        input.name = 'cf-turnstile-response';
                        input.value = token;
                        document.body.appendChild(input);
                    } else {
                        input.value = token;
                    }

                    const turnstileEl = document.querySelector('.cf-turnstile') || document.querySelector('[data-sitekey]');
                    if (turnstileEl && typeof turnstileEl.reset === 'function') {
                        turnstileEl.reset();
                    }
                }
                """,
                token,
            )
            self._log.info("[CaptchaManager] Turnstile token injected.")
            return True
        except Exception as exc:
            self._log.error(f"[CaptchaManager] Turnstile injection error: {exc}")
            return False

    async def _inject_recaptcha(self, token: str) -> bool:
        """注入 reCAPTCHA token."""
        try:
            await self._page.evaluate(
                """
                (token) => {
                    let textarea = document.querySelector('textarea[name="g-recaptcha-response"]');
                    if (textarea) {
                        textarea.textContent = token;
                        textarea.dispatchEvent(new Event('input', { bubbles: true }));
                    } else {
                        textarea = document.createElement('textarea');
                        textarea.name = 'g-recaptcha-response';
                        textarea.style.display = 'none';
                        textarea.textContent = token;
                        document.body.appendChild(textarea);
                    }

                    const callback = document.querySelector('[data-callback]') ||
                                     document.querySelector('[data-callback-name]');
                    if (callback) {
                        const callbackName = callback.getAttribute('data-callback') ||
                                            callback.getAttribute('data-callback-name');
                        if (callbackName && typeof window[callbackName] === 'function') {
                            window[callbackName](token);
                        }
                    }

                    if (window.___grecaptcha_cfg) {
                        const clientIds = Object.keys(window.___grecaptcha_cfg.clients || {});
                        clientIds.forEach(clientId => {
                            const client = window.___grecaptcha_cfg.clients[clientId];
                            if (client && typeof client.render === 'function') {
                                client.reset(clientId);
                            }
                        });
                    }
                }
                """,
                token,
            )
            self._log.info("[CaptchaManager] reCAPTCHA token injected.")
            return True
        except Exception as exc:
            self._log.error(f"[CaptchaManager] reCAPTCHA injection error: {exc}")
            return False

    async def _inject_hcaptcha(self, token: str) -> bool:
        """注入 hCaptcha token."""
        try:
            await self._page.evaluate(
                """
                (token) => {
                    let textarea = document.querySelector('textarea[name="h-captcha-response"]');
                    if (textarea) {
                        textarea.textContent = token;
                        textarea.dispatchEvent(new Event('input', { bubbles: true }));
                    } else {
                        textarea = document.createElement('textarea');
                        textarea.name = 'h-captcha-response';
                        textarea.style.display = 'none';
                        textarea.textContent = token;
                        document.body.appendChild(textarea);
                    }

                    const callback = document.querySelector('[data-callback]');
                    if (callback) {
                        const callbackName = callback.getAttribute('data-callback');
                        if (callbackName && typeof window[callbackName] === 'function') {
                            window[callbackName](token);
                        }
                    }
                }
                """,
                token,
            )
            self._log.info("[CaptchaManager] hCaptcha token injected.")
            return True
        except Exception as exc:
            self._log.error(f"[CaptchaManager] hCaptcha injection error: {exc}")
            return False

    async def wait_for_done(
        self,
        timeout_ms: int = 30_000,
        poll_interval_ms: int = 1000,
    ) -> bool:
        """等待验证码挑战完成 (iframe 消失或回调触发).

        Args:
            timeout_ms: 最大等待时间
            poll_interval_ms: 轮询间隔

        Returns:
            是否在超时前检测到完成信号
        """
        start_time = time.monotonic()
        captcha_type = self._config.captcha_type

        while (time.monotonic() - start_time) * 1000 < timeout_ms:
            if captcha_type == CaptchaType.TURNSTILE:
                iframe = await self._page.query_selector("iframe[src*='turnstile']")
                if not iframe:
                    self._log.info("[CaptchaManager] Turnstile iframe removed (solved).")
                    return True

                parent = await iframe.evaluate("el => el.parentElement")
                if parent:
                    has_success = await parent.evaluate(
                        "p => p && (p.textContent || '').includes('verified')"
                    )
                    if has_success:
                        return True

            elif captcha_type in (CaptchaType.RECAPTCHA_V2, CaptchaType.RECAPTCHA_V3):
                textarea = await self._page.query_selector("textarea[name='g-recaptcha-response']")
                if textarea:
                    content = await textarea.text_content()
                    if content and len(content) > 50:
                        self._log.info("[CaptchaManager] reCAPTCHA textarea filled (solved).")
                        return True

            await asyncio.sleep(poll_interval_ms / 1000)

        self._log.warning(f"[CaptchaManager] Captcha wait timeout after {timeout_ms}ms.")
        return False

    @property
    def solved_token(self) -> CaptchaToken | None:
        """返回最近一次识别的 token."""
        return self._solved_token

    @property
    def is_solved(self) -> bool:
        """是否已成功识别."""
        return self._solved_token is not None
