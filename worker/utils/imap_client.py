"""IMAP 邮件接码工具.

封装 imap-tools，提供异步风格的验证码/链接提取能力。
"""

from __future__ import annotations

import asyncio
import imaplib
import re
import time
from typing import Protocol

from imap_tools import AND, OR
from imap_tools.mailbox import MailBox
from imap_tools.message import MailMessage


class LoggerProtocol(Protocol):
    def info(self, msg: str, /) -> None: ...
    def debug(self, msg: str, /) -> None: ...
    def warning(self, msg: str, /) -> None: ...
    def error(self, msg: str, /) -> None: ...


def _sync_imap_call(
    func,
    *args,
    timeout: float = 30.0,
) -> MailMessage | None:
    """在子线程中同步执行 IMAP 操作，避免阻塞事件循环."""
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(func, *args)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            return None


async def fetch_verification_code(
    host: str,
    port: int,
    email: str,
    password: str,
    sender: str,
    keyword: str,
    max_retries: int = 20,
    poll_interval: float = 5.0,
) -> str:
    """IMAP 轮询提取验证码.

    Args:
        host: IMAP 服务器地址
        port: IMAP 端口 (993 for SSL)
        email: 邮箱地址
        password: 邮箱密码
        sender: 发件人过滤 (如 noreply@cursor.com)
        keyword: 邮件关键词 (如 "Your verification code is")
        max_retries: 最大轮询次数
        poll_interval: 每次轮询间隔 (秒)

    Returns:
        提取到的验证码字符串

    Raises:
        TimeoutError: 超时未收到验证码邮件
    """
    loop = asyncio.get_running_loop()

    for attempt in range(max_retries):
        try:
            def _fetch() -> MailMessage | None:
                with MailBox(host, port=port).tls(
                    email, password
                ) as mailbox:
                    # 搜索发件人包含关键词的最新邮件
                    messages = mailbox.fetch(
                        AND(
                            from_=sender,
                            text_=keyword,
                        ),
                        reverse=True,
                        limit=1,
                    )
                    for msg in messages:
                        return msg
                    return None

            msg: MailMessage | None = await loop.run_in_executor(
                None, lambda: _sync_imap_call(_fetch)
            )

            if msg and msg.html:
                # 从 HTML 正文提取验证码 (通常是 6 位数字)
                code_match = re.search(r"\b(\d{4,8})\b", msg.html)
                if code_match:
                    code = code_match.group(1)
                    # 过滤掉可能匹配到电话号码等的纯数字
                    if 4 <= len(code) <= 8:
                        return code

        except Exception as exc:
            await asyncio.sleep(poll_interval)
            continue

        await asyncio.sleep(poll_interval)

    raise TimeoutError(
        f"Verification email not found after {max_retries * poll_interval}s. "
        f"sender={sender}, keyword={keyword}"
    )


async def fetch_verification_link(
    host: str,
    port: int,
    email: str,
    password: str,
    sender: str,
    keyword: str,
    max_retries: int = 20,
    poll_interval: float = 5.0,
) -> str:
    """IMAP 轮询提取验证链接.

    Args:
        host: IMAP 服务器地址
        port: IMAP 端口
        email: 邮箱地址
        password: 邮箱密码
        sender: 发件人过滤
        keyword: 邮件关键词
        max_retries: 最大轮询次数
        poll_interval: 每次轮询间隔

    Returns:
        提取到的验证链接 URL

    Raises:
        TimeoutError: 超时未收到验证邮件
    """
    loop = asyncio.get_running_loop()

    for attempt in range(max_retries):
        try:
            def _fetch() -> str | None:
                with MailBox(host, port=port).tls(email, password) as mailbox:
                    messages = mailbox.fetch(
                        AND(from_=sender, text_=keyword),
                        reverse=True,
                        limit=1,
                    )
                    for msg in messages:
                        # 从 HTML 中提取 http(s) 链接
                        urls = re.findall(
                            r"https?://[^\s<>\"{}|\\^`\[\]]+", msg.html or (msg.text or "")
                        )
                        # 取第一个看起来像验证链接的 URL
                        for url in urls:
                            if "verify" in url.lower() or "confirm" in url.lower() or "activate" in url.lower():
                                return url
                        # 如果没找到特征链接，返回第一个 https 链接
                        if urls:
                            return urls[0]
                    return None

            link = await loop.run_in_executor(None, lambda: _sync_imap_call(_fetch))

            if link:
                return link

        except Exception:
            await asyncio.sleep(poll_interval)
            continue

        await asyncio.sleep(poll_interval)

    raise TimeoutError(
        f"Verification link not found after {max_retries * poll_interval}s. "
        f"sender={sender}, keyword={keyword}"
    )
