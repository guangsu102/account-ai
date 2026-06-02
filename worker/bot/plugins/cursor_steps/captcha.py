"""Cursor 注册步骤 2: 验证码处理 (Turnstile)."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page
    from worker.bot.models import BrowserProfile


TURNSTILE_SELECTOR = "[data-sitekey]"


async def detect_turnstile_sitekey(page: "Page", log) -> str | None:
    """检测页面中 Turnstile 验证码的 sitekey.

    Returns:
        sitekey 字符串，未检测到时返回 None
    """
    sitekey_el = await page.query_selector(TURNSTILE_SELECTOR)
    if not sitekey_el:
        log.info("[cursor] No Turnstile challenge detected.")
        return None
    return await sitekey_el.get_attribute("data-sitekey")


async def handle_captcha(
    page: "Page",
    captcha_api_key: str,
    captcha_provider: str,
    profile: "BrowserProfile",
    register_url: str,
    log,
) -> None:
    """使用 CaptchaManager 统一处理 Cloudflare Turnstile 挑战.

    流程:
    1. 从页面检测 Turnstile sitekey
    2. 调用打码平台获取 token
    3. 注入 token 并等待验证通过
    """
    from worker.bot.captcha_solver import CaptchaConfig, CaptchaManager

    if not captcha_api_key:
        log.warning("[cursor] No captcha_api_key, waiting for manual solve...")
        await page.wait_for_timeout(30_000)
        return

    sitekey = await detect_turnstile_sitekey(page, log)
    if not sitekey:
        return

    log.info(f"[cursor] Turnstile detected, sitekey={sitekey[:16]}...")

    config = CaptchaConfig(
        captcha_type="TURNSTILE",
        sitekey=sitekey,
        page_url=register_url,
        provider=captcha_provider,
        api_key=captcha_api_key,
        proxy_url=getattr(profile, "proxy_url", ""),
        user_agent=getattr(profile, "user_agent", ""),
    )

    manager = CaptchaManager(page, config, logger=log)
    token = await manager.solve()

    if token:
        await manager.inject_token(token)
        await manager.wait_for_done(timeout_ms=20_000)
        log.info("[cursor] Turnstile challenge resolved.")
    else:
        log.warning("[cursor] Turnstile solving failed, proceeding anyway.")
