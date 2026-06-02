"""Windsurf AI 平台自动化插件.

继承 BaseBot，实现 Windsurf 专属注册流程：
- Windsurf 基于 Codeium，注册地址和验证规则不同
- IMAP 极速提取规则针对 no-reply@codeium.com
- Pro 权益激活流 (PROMO_CODE 策略)
"""

from __future__ import annotations

import asyncio
from typing import Any

from worker.bot.base_bot import BaseBot
from worker.bot.bot_loader import register_bot
from worker.bot.captcha_solver import CaptchaConfig, CaptchaManager, CaptchaType
from worker.bot.models import BrowserProfile
from worker.utils.human_behavior import HumanBehavior


@register_bot
class WindsurfBot(BaseBot):
    """Windsurf AI 注册自动化 Bot.

    Windsurf 注册走 codeium.com 域名，验证邮件来自 no-reply@codeium.com。
    Phase 3 增强：MAIL_SENDER / MAIL_KEYWORD / PROMO_CODE 从 BrowserProfile 动态读取，
    支持一个 Bot 镜像适配所有平台。
    """

    platform_key = "windsurf"
    REGISTER_URL = "https://codeium.com/windsurf"
    # Phase 2 硬编码默认值（Profile 未注入时使用）
    DEFAULT_MAIL_SENDER = "no-reply@codeium.com"
    DEFAULT_MAIL_KEYWORD = "verify"
    DEFAULT_PROMO_CODE: str | None = None

    def __init__(
        self,
        email: str,
        password: str,
        profile: BrowserProfile | None = None,
        *,
        promo_code: str | None = None,
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        email_asset_id: int = 0,  # Task 4: 关联邮箱资产 ID
        # ── Master 回调参数 (Phase 3 新增) ─────────────────
        master_api_url: str = "",
        api_key: str = "",
        task_id: int = 0,
        **kwargs,
    ) -> None:
        """初始化 Windsurf Bot.

        Args:
            email: 邮箱地址
            password: 邮箱密码
            profile: 浏览器配置
            promo_code: Windsurf 邀请码 (覆盖 profile 默认值)
            captcha_api_key: 打码平台 API Key (Windsurf 通常不需要)
            captcha_provider: 打码平台名称
            email_asset_id: 关联的 EmailAsset 表主键 (Task 4)
            master_api_url: Master API 地址 (Phase 3)
            api_key: API 密钥 (Phase 3)
            task_id: 任务 ID (Phase 3)
        """
        super().__init__(
            email,
            password,
            profile,
            logger=kwargs.get("logger"),
            master_api_url=master_api_url,
            api_key=api_key,
            task_id=task_id,
        )
        # Phase 3: 优先使用 profile.mail_sender / mail_keyword，fallback 到默认值
        p = self.profile
        self.mail_sender: str = (
            getattr(p, "mail_sender", "") or self.DEFAULT_MAIL_SENDER
        )
        self.mail_keyword: str = (
            getattr(p, "mail_keyword", "") or self.DEFAULT_MAIL_KEYWORD
        )
        # promo_code: __init__ 参数 > profile.promo_code > DEFAULT_PROMO_CODE
        self.promo_code = (
            promo_code
            or getattr(p, "promo_code", "")
            or self.DEFAULT_PROMO_CODE
            or ""
        )
        self.captcha_api_key = captcha_api_key
        self.captcha_provider = captcha_provider
        self.email_asset_id = email_asset_id  # Task 4
        self._verification_link: str | None = None
        self._human: HumanBehavior | None = None

    def _browser_type_name(self) -> str:
        return "chromium"

    async def _setup(self) -> None:
        """初始化 Playwright + 浏览器 + 拟人化引擎."""
        await super()._setup()
        self._human = HumanBehavior.create_stealth(self.page, logger=self._log)

    async def _execute_flow(self) -> None:
        """执行 Windsurf 注册全流程."""
        # ── Phase 3: 上报注册中状态 ───────────────────────
        await self._report_status(
            status="REGISTERING",
            step_detail="Starting Windsurf registration flow",
        )
        await self._navigate_signup()
        await self._fill_signup_form()

        # ── Phase 3: 上报等待验证码状态 ────────────────────
        await self._report_status(
            status="WAITING_CODE",
            step_detail="Waiting for verification email",
        )
        await self._wait_verification_email()
        await self._open_verification_link()

        # ── Phase 3: 权益获取阶段 ──────────────────────────
        upgrade = getattr(self.profile, "upgrade_strategy", "NONE") or "NONE"
        await self._report_status(
            status="GETTING_PRO_OR_BINDING",
            sub_status=None,
            step_detail=f"Applying upgrade strategy: {upgrade}",
        )

        if self.promo_code:
            await self._apply_promo_code()
        await self._activate_pro()

    # ── 步骤 1: 打开注册页 ────────────────────────────

    async def _navigate_signup(self) -> None:
        await self.page.goto(self.REGISTER_URL, wait_until="domcontentloaded")
        await asyncio.sleep(2)
        self._log.info("[windsurf] Windsurf signup page loaded.")

        # 尝试点击跳转到独立注册页
        try:
            signup_link = await self.page.query_selector(
                'a[href*="/signup"], a[href*="/register"]'
            )
            if signup_link:
                href = await signup_link.get_attribute("href")
                await self.page.goto(
                    f"https://codeium.com{href}" if href.startswith("/") else href,
                    wait_until="domcontentloaded",
                )
                await asyncio.sleep(1.5)
        except Exception:
            pass

    # ── 步骤 2: 填写注册表单 ───────────────────────────

    async def _fill_signup_form(self) -> None:
        """填写邮箱并提交 (Windsurf 不需要密码注册阶段)."""
        await self._human_type_email()
        await self._human_click_signup_button()

    async def _human_type_email(self) -> None:
        email_input = await self.page.wait_for_selector(
            'input[type="email"], input[name="email"], input[placeholder*="email" i], '
            'input[placeholder*="Email" i]',
            timeout=10_000,
        )
        await email_input.click()
        await self._human_type(email_input, self.email)
        self._log.info(f"[windsurf] Email typed: {self.email}")

    async def _human_click_signup_button(self) -> None:
        await self.page.click(
            'button[type="submit"], button:has-text("Continue"), '
            'button:has-text("Sign Up"), button:has-text("Get Started")'
        )
        await asyncio.sleep(3)
        self._log.info("[windsurf] Signup submitted.")

    # ── 步骤 3: IMAP 轮询验证码 ─────────────────────

    async def _wait_verification_email(self) -> None:
        """IMAP 轮询提取验证链接 (Windsurf 发激活链接而非验证码)."""
        self._log.info(
            f"[windsurf] Waiting for verification email to {self.email}..."
        )
        for attempt in range(20):
            link = await self._imap_fetch_verification_link()
            if link:
                self._verification_link = link
                self._log.info(f"[windsurf] Verification link received: {link[:60]}...")
                return
            await asyncio.sleep(5)

        raise TimeoutError("[windsurf] Verification email timeout (100s).")

    async def _imap_fetch_verification_link(self) -> str | None:
        """IMAP 读取邮件中的验证链接."""
        try:
            from worker.utils.imap_client import fetch_verification_link
        except ImportError:
            self._log.warning("[windsurf] imap_client not available.")
            return None

        imap_host = self.profile.extra.get("imap_host", "imap.gmail.com")
        imap_port = self.profile.extra.get("imap_port", 993)

        try:
            link = await fetch_verification_link(
                host=imap_host,
                port=imap_port,
                email=self.email,
                password=self.password,
                sender=self.mail_sender,
                keyword=self.mail_keyword,
            )
            return link
        except Exception as exc:
            self._log.debug(f"[windsurf] IMAP fetch error (will retry): {exc}")
            return None

    # ── 步骤 4: 点击验证链接 ─────────────────────────

    async def _open_verification_link(self) -> None:
        if not self._verification_link:
            raise RuntimeError("[windsurf] No verification link to open.")

        await self.page.goto(self._verification_link, wait_until="domcontentloaded")
        await asyncio.sleep(3)
        self._log.info("[windsurf] Verification link opened.")

    # ── 步骤 5: 填写邀请码 (可选) ───────────────────

    async def _apply_promo_code(self) -> None:
        if not self.promo_code:
            return

        try:
            promo_input = await self.page.query_selector(
                'input[placeholder*="code" i], input[name="promo"], '
                'input[placeholder*="Invite" i]'
            )
            if promo_input:
                await promo_input.click()
                await self._human_type(promo_input, self.promo_code)
                await asyncio.sleep(0.5)
                await self.page.click(
                    'button:has-text("Apply"), button:has-text("Redeem"), '
                    'button:has-text("Activate")'
                )
                await asyncio.sleep(2)
                self._log.info(f"[windsurf] Promo code applied: {self.promo_code}")
        except Exception as exc:
            self._log.warning(f"[windsurf] Promo code apply failed: {exc}")

    # ── 步骤 6: Pro 权益激活 ────────────────────────

    async def _activate_pro(self) -> None:
        """激活 Windsurf Pro 权益.

        在注册验证完成后，模拟点击升级按钮或通过 URL 参数激活 Pro。
        """
        try:
            # 方式 A: 直接导航到 Pro 激活页
            await self.page.goto(
                "https://codeium.com/windsurf/checkout?plan=pro",
                wait_until="domcontentloaded",
            )
            await asyncio.sleep(2)

            # 尝试点击升级按钮
            upgrade_btn = await self.page.query_selector(
                'button:has-text("Upgrade to Pro"), '
                'button:has-text("Start Pro Trial"), '
                'a[href*="upgrade"]'
            )
            if upgrade_btn:
                await upgrade_btn.click()
                await asyncio.sleep(3)
                self._log.info("[windsurf] Pro upgrade triggered.")

            # 方式 B: 从 URL 参数激活
            await self.page.goto(
                f"https://codeium.com/windsurf?promo={self.promo_code or ''}",
                wait_until="domcontentloaded",
            )
            await asyncio.sleep(2)
        except Exception as exc:
            self._log.warning(f"[windsurf] Pro activation error: {exc}")

    # ── 凭证提取 ──────────────────────────────────────

    async def _extract_credentials(self) -> dict[str, Any]:
        base = await super()._extract_credentials()

        # 提取 Codeium/Windsurf 特有 Token
        token = await self._extract_codeium_token()
        if token:
            base["bearer_token"] = token

        # Task 4: email_asset_id 关联
        if self.email_asset_id:
            base["email_asset_id"] = self.email_asset_id

        return base

    async def _extract_codeium_token(self) -> str | None:
        """从 localStorage 提取 Codeium 认证 Token."""
        try:
            token = await self.page.evaluate(
                """
                () => {
                    const keys = Object.keys(localStorage);
                    for (const key of keys) {
                        if (key.includes('access_token') ||
                            key.includes('codeium') ||
                            key.includes('windsurf_token')) {
                            const val = localStorage.getItem(key);
                            if (val && val.length > 10) return val;
                        }
                    }
                    return null;
                }
                """
            )
            return token
        except Exception:
            return None

    # ── 拟人化输入 ────────────────────────────────────

    async def _human_type(self, element: Any, text: str) -> None:
        """使用 HumanBehavior 引擎执行拟人化输入."""
        if self._human:
            await element.click()
            await self.page.keyboard.press("Control+a")
            await self.page.keyboard.press("Backspace")
            await self._human.type(text)
        else:
            import random
            await element.click()
            await self.page.keyboard.press("Control+a")
            await self.page.keyboard.press("Backspace")
            for char in text:
                await asyncio.sleep(random.uniform(0.04, 0.18))
                await self.page.keyboard.type(char, delay=0)
