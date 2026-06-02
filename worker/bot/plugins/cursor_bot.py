"""Cursor AI 平台自动化插件 (Thin Facade)."""

import asyncio
from typing import Any

from worker.bot.base_bot import BaseBot
from worker.bot.bot_loader import register_bot
from worker.bot.models import BrowserProfile
from worker.bot.plugins.cursor_steps import (
    inject_device_fingerprint,
    handle_captcha,
    fill_signup_form,
    submit_verification_code,
    apply_promo_code,
    extract_bearer_token,
    extract_trial_end_date_and_level,
    fill_credit_card,
)
from worker.utils.human_behavior import HumanBehavior


@register_bot
class CursorBot(BaseBot):
    """Cursor AI 注册自动化 Bot.

    注册流程：注入指纹 → 打开注册页 → 验证码 → 填表单 → 等验证码 → 填验证码 → (邀请码) → 完成。
    Phase 3 增强：MAIL_SENDER / MAIL_KEYWORD / PROMO_CODE 从 BrowserProfile 动态读取，
    支持一个 Bot 镜像适配所有平台。

    内部委托给 cursor_steps 子模块：
      - fingerprint: 设备指纹注入
      - captcha: Turnstile 验证码处理
      - signup: 表单填写与验证码提交
      - credentials: 凭证提取
      - credit_card: 信用卡填写
    """

    platform_key = "cursor"
    REGISTER_URL = "https://www.cursor.com/signup"
    DEFAULT_MAIL_SENDER = "noreply@cursor.com"
    DEFAULT_MAIL_KEYWORD = "Your verification code is"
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
        machine_id: str = "",
        email_asset_id: int = 0,
        master_api_url: str = "",
        api_key: str = "",
        task_id: int = 0,
        **kwargs,
    ) -> None:
        """初始化 Cursor Bot."""
        super().__init__(
            email,
            password,
            profile,
            logger=kwargs.get("logger"),
            master_api_url=master_api_url,
            api_key=api_key,
            task_id=task_id,
        )
        p = self.profile
        self.mail_sender: str = (
            getattr(p, "mail_sender", "") or self.DEFAULT_MAIL_SENDER
        )
        self.mail_keyword: str = (
            getattr(p, "mail_keyword", "") or self.DEFAULT_MAIL_KEYWORD
        )
        self.promo_code = (
            promo_code
            or getattr(p, "promo_code", "")
            or self.DEFAULT_PROMO_CODE
            or ""
        )
        self.captcha_api_key = captcha_api_key
        self.captcha_provider = captcha_provider
        self.machine_id = machine_id
        self.email_asset_id = email_asset_id
        self.credit_card_id: int = kwargs.pop("credit_card_id", 0)
        self._verification_code: str | None = None
        self._human: HumanBehavior | None = None

    def _browser_type_name(self) -> str:
        return "chromium"

    async def _setup(self) -> None:
        """初始化 Playwright + 浏览器 + 拟人化引擎."""
        await super()._setup()
        self._human = HumanBehavior.create_stealth(
            self.page,
            logger=self._log,
        )

    async def _execute_flow(self) -> None:
        """执行 Cursor 注册全流程."""
        await self._report_status(
            status="REGISTERING",
            step_detail="Starting Cursor registration flow",
        )
        await inject_device_fingerprint(self.context, self._log)
        await self._navigate_signup()
        await handle_captcha(
            page=self.page,
            captcha_api_key=self.captcha_api_key,
            captcha_provider=self.captcha_provider,
            profile=self.profile,
            register_url=self.REGISTER_URL,
            log=self._log,
        )
        await fill_signup_form(self.page, self.email, self._human, self._log)

        await self._report_status(
            status="WAITING_CODE",
            step_detail="Waiting for verification email",
        )
        await self._wait_verification_email()
        await submit_verification_code(
            self.page, self._verification_code or "", self._human, self._log
        )

        upgrade = getattr(self.profile, "upgrade_strategy", "NONE") or "NONE"
        await self._report_status(
            status="GETTING_PRO_OR_BINDING",
            sub_status=None,
            step_detail=f"Applying upgrade strategy: {upgrade}",
        )

        if upgrade == "REQUIRE_CARD":
            await fill_credit_card(
                page=self.page,
                profile=self.profile,
                human=self._human,
                log=self._log,
                credit_card_id=self.credit_card_id,
                report_callback=self._report_status,
            )
        elif upgrade == "PROMO_CODE" and self.promo_code:
            await apply_promo_code(self.page, self.promo_code, self._human, self._log)

    async def _navigate_signup(self) -> None:
        await self.page.goto(self.REGISTER_URL, wait_until="domcontentloaded")
        await asyncio.sleep(1.5)
        self._log.info("[cursor] Signup page loaded.")

    async def _wait_verification_email(self) -> None:
        """IMAP 轮询等待验证码，最多重试 20 次 (约 100s)."""
        self._log.info(f"[cursor] Waiting for verification email to {self.email}...")
        for attempt in range(20):
            code = await self._imap_fetch_code()
            if code:
                self._verification_code = code
                self._log.info(f"[cursor] Verification code received: {code}")
                return
            await asyncio.sleep(5)
        raise TimeoutError("[cursor] Verification email timeout (100s).")

    async def _imap_fetch_code(self) -> str | None:
        """IMAP 读取邮件验证码."""
        try:
            from worker.utils.imap_client import fetch_verification_code
        except ImportError:
            self._log.warning("[cursor] imap-tools not available for IMAP fetch.")
            return None

        imap_host = self.profile.extra.get("imap_host", "imap.gmail.com")
        imap_port = self.profile.extra.get("imap_port", 993)

        try:
            return await fetch_verification_code(
                host=imap_host,
                port=imap_port,
                email=self.email,
                password=self.password,
                sender=self.mail_sender,
                keyword=self.mail_keyword,
            )
        except Exception as exc:
            self._log.debug(f"[cursor] IMAP fetch error (will retry): {exc}")
            return None

    async def _extract_credentials(self) -> dict[str, Any]:
        """提取 Cursor 注册后的凭证."""
        from datetime import datetime, timezone

        base = await super()._extract_credentials()

        token = await extract_bearer_token(self.page)
        if token:
            base["access_token"] = token
        if self.machine_id:
            base["machine_id"] = self.machine_id
        if self.email_asset_id:
            base["email_asset_id"] = self.email_asset_id

        base["token_imported_at"] = datetime.now(timezone.utc).isoformat()

        trial_end_date, account_level = await extract_trial_end_date_and_level(
            self.page, self._log
        )
        if trial_end_date:
            base["trial_end_date"] = trial_end_date
        if account_level:
            base["account_level"] = account_level

        return base
