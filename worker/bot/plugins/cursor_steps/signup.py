"""Cursor 注册步骤 3: 表单填写、验证码提交、邀请码."""

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page


async def _human_type(page: "Page", element, text: str, log) -> None:
    """拟人化输入：委托给 HumanBehavior 引擎."""
    import random

    await element.click()
    await page.keyboard.press("Control+a")
    await page.keyboard.press("Backspace")
    for char in text:
        delay = random.uniform(0.04, 0.18)
        await asyncio.sleep(delay)
        await page.keyboard.type(char, delay=0)


async def fill_signup_form(page: "Page", email: str, human, log) -> None:
    """填写邮箱和密码表单并提交."""
    await _human_type_email(page, email, human, log)
    await _click_signup_button(page, log)


async def _human_type_email(page: "Page", email: str, human, log) -> None:
    """拟人化邮箱输入 (随机延迟 + 错误退格)."""
    email_input = await page.wait_for_selector(
        'input[type="email"], input[name="email"], input[placeholder*="email" i]',
        timeout=10_000,
    )
    if human:
        await human.type(email)
    else:
        await _human_type(page, email_input, email, log)
    log.info(f"[cursor] Email typed: {email}")


async def _click_signup_button(page: "Page", log) -> None:
    await page.click(
        'button[type="submit"], button:has-text("Continue"), button:has-text("Sign up")'
    )
    await asyncio.sleep(2)
    log.info("[cursor] Signup form submitted.")


async def submit_verification_code(page: "Page", verification_code: str, human, log) -> None:
    """提交邮箱验证码."""
    if not verification_code:
        raise RuntimeError("[cursor] No verification code to submit.")

    code_input = await page.wait_for_selector(
        'input[maxlength="6"], input[placeholder*="code" i], input[name="code"]',
        timeout=10_000,
    )
    if human:
        await human.type(verification_code)
    else:
        await _human_type(page, code_input, verification_code, log)
    await asyncio.sleep(0.5)
    await page.click('button[type="submit"], button:has-text("Verify")')
    await asyncio.sleep(3)
    log.info("[cursor] Verification code submitted.")


async def apply_promo_code(page: "Page", promo_code: str, human, log) -> None:
    """填写邀请码/促销码."""
    if not promo_code:
        return

    try:
        promo_input = await page.query_selector(
            'input[placeholder*="code" i], input[name="promo"]'
        )
        if promo_input:
            if human:
                await human.type(promo_code)
            else:
                await _human_type(page, promo_input, promo_code, log)
            await asyncio.sleep(0.5)
            await page.click('button:has-text("Apply"), button:has-text("Redeem")')
            await asyncio.sleep(2)
            log.info(f"[cursor] Promo code applied: {promo_code}")
    except Exception as exc:
        log.warning(f"[cursor] Promo code apply failed: {exc}")
