"""Cursor 注册步骤 5: 信用卡填写."""

import asyncio
import base64
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page
    from worker.bot.models import BrowserProfile


async def fill_credit_card(
    page: "Page",
    profile: "BrowserProfile",
    human,
    log,
    credit_card_id: int = 0,
    report_callback=None,
) -> None:
    """填写信用卡信息以完成 Pro Trial 升级.

    访问 /settings/billing 页面，在信用卡表单中填写：
    卡号、有效期、CVV、账单邮编、持卡人姓名。

    敏感数据通过 profile.extra 传递（来自 WorkerSettings），容器销毁后自动消失。

    异常处理：
      - 找不到表单元素：跳过，不阻塞流程（允许降级为 FREE 账号）
      - 填写失败：截图上报 Master，由 Master 处理
    """
    card_bin = getattr(profile, "extra", {}).get("card_bin", "")
    card_number = getattr(profile, "extra", {}).get("card_number", "")
    card_expiry = getattr(profile, "extra", {}).get("card_expiry", "")
    card_cvv = getattr(profile, "extra", {}).get("card_cvv", "")
    card_billing_zip = getattr(profile, "extra", {}).get("card_billing_zip", "")
    cardholder_name = getattr(profile, "extra", {}).get("cardholder_name", "")

    if report_callback:
        await report_callback(
            status="GETTING_PRO_OR_BINDING",
            sub_status="BINDING_CARD",
            card_info={
                "credit_card_id": credit_card_id or None,
                "card_bin": card_bin,
                "last_four": card_number[-4:] if len(card_number) >= 4 else "",
            },
            step_detail=f"Starting credit card binding (last_four={card_number[-4:] if len(card_number) >= 4 else 'N/A'})",
        )

    if not card_number:
        log.warning("[cursor] No credit card info provided, skipping card fill.")
        if report_callback:
            await report_callback(
                status="GETTING_PRO_OR_BINDING",
                sub_status="CARD_REJECTED",
                error_message="No credit card info provided",
                step_detail="Credit card binding skipped: no card info",
            )
        return

    last_four = card_number[-4:]
    log.info(f"[cursor] Filling credit card ending in {last_four}...")

    try:
        await page.goto(
            "https://www.cursor.com/settings/billing",
            wait_until="domcontentloaded",
            timeout=15_000,
        )
        await page.wait_for_timeout(2000)

        upgrade_btn = await page.query_selector(
            'button:has-text("Upgrade to Pro"), '
            'button:has-text("Add Card"), '
            'a[href*="upgrade"]'
        )
        if upgrade_btn:
            await upgrade_btn.click()
            await page.wait_for_timeout(2000)

        async def _fill_field(selector: str, value: str) -> bool:
            field = await page.query_selector(selector)
            if field:
                if human:
                    await human.type(value)
                else:
                    await field.click()
                    await page.keyboard.press("Control+a")
                    await page.keyboard.press("Backspace")
                    for char in value:
                        import random
                        await asyncio.sleep(random.uniform(0.04, 0.18))
                        await page.keyboard.type(char, delay=0)
                await asyncio.sleep(0.5)
                return True
            return False

        await _fill_field(
            'input[placeholder*="card" i], input[name="cardNumber"], '
            'input[autocomplete="cc-number"]',
            card_number,
        )
        await _fill_field(
            'input[placeholder*="MM" i], input[name="expiry"], '
            'input[autocomplete="cc-exp"]',
            card_expiry,
        )
        await _fill_field(
            'input[placeholder*="CVV" i], input[name="cvv"], '
            'input[autocomplete="cc-csc"]',
            card_cvv,
        )
        await _fill_field(
            'input[placeholder*="ZIP" i], input[placeholder*="Postal" i], '
            'input[name="zip"], input[autocomplete="postal-code"]',
            card_billing_zip,
        )
        if cardholder_name:
            await _fill_field(
                'input[placeholder*="name" i]:not([placeholder*="email"]), '
                'input[autocomplete="cc-name"]',
                cardholder_name,
            )

        await page.wait_for_timeout(1000)

        submit_btn = await page.query_selector(
            'button:has-text("Add Card"), button:has-text("Submit"), '
            'button:has-text("Confirm"), button[type="submit"]'
        )
        if submit_btn:
            await submit_btn.click()
            log.info("[cursor] Credit card form submitted.")
            await page.wait_for_timeout(3000)
        else:
            log.warning("[cursor] Card submit button not found.")

    except Exception as exc:
        log.warning(f"[cursor] Credit card fill error: {exc}")
        screenshot_base64: str | None = None
        try:
            screenshot = await page.screenshot()
            screenshot_base64 = base64.b64encode(screenshot).decode()
        except Exception:
            pass
        if report_callback:
            await report_callback(
                status="GETTING_PRO_OR_BINDING",
                sub_status="CARD_REJECTED",
                card_info={
                    "credit_card_id": credit_card_id or None,
                    "card_bin": card_bin,
                    "last_four": last_four,
                },
                screenshot_base64=screenshot_base64,
                error_message=str(exc),
                step_detail=f"Credit card binding failed: {exc}",
            )
