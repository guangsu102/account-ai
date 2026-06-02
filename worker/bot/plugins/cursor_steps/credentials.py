"""Cursor 注册步骤 4: 凭证提取."""

from datetime import datetime, timedelta, timezone as tz
from typing import Any

from playwright.async_api import Page


async def extract_bearer_token(page: Page) -> str | None:
    """从 localStorage 提取 Cursor 认证 Token."""
    try:
        return await page.evaluate(
            """
            () => {
                const keys = Object.keys(localStorage);
                for (const key of keys) {
                    if (key.toLowerCase().includes('token') ||
                        key.toLowerCase().includes('auth') ||
                        key.toLowerCase().includes('session')) {
                        const val = localStorage.getItem(key);
                        if (val && val.length > 20) return val;
                    }
                }
                return null;
            }
            """
        )
    except Exception:
        return None


async def extract_trial_end_date_and_level(page: Page, log) -> tuple[str | None, str | None]:
    """从 Cursor 账户设置页提取试用到期时间和账号等级.

    访问 /settings/billing 页面，解析试用期剩余天数或具体到期日期，
    以及账号等级（FREE / PRO_TRIAL / PRO）。

    Returns:
        tuple[str | None, str | None]: (trial_end_date ISO字符串, account_level)
        解析失败时返回 (None, None)，不阻塞流程。
    """
    try:
        await page.goto(
            "https://www.cursor.com/settings/billing",
            wait_until="domcontentloaded",
        )
        await page.wait_for_timeout(2000)

        raw = await page.evaluate(
            """
            () => {
                const text = document.body.innerText.toLowerCase();
                let level = 'FREE';
                if (text.includes('pro trial') || text.includes('trial')) level = 'PRO_TRIAL';
                if (text.includes('pro') && !text.includes('pro trial')) level = 'PRO';
                const absMatch = text.match(/trial ends on\\s+([\\d-]+)/);
                if (absMatch) return { level, date: absMatch[1] };
                const relMatch = text.match(/(\\d+)\\s+days?\\s+left/);
                if (relMatch) return { level, days: parseInt(relMatch[1]) };
                return { level, date: null };
            }
            """
        )

        if not raw:
            return None, None

        trial_end_date: str | None = None
        if raw.get("date"):
            trial_end_date = datetime.strptime(
                raw["date"], "%Y-%m-%d"
            ).replace(tzinfo=tz.utc).isoformat()
        elif raw.get("days"):
            days = int(raw["days"])
            end = datetime.now(tz.utc) + timedelta(days=days)
            trial_end_date = end.isoformat()

        return trial_end_date, raw.get("level", "FREE")

    except Exception:
        log.debug("[cursor] Failed to extract trial_end_date / account_level.")
        return None, None
