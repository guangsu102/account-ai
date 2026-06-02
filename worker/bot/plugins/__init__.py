"""Playwright 平台插件包.

每个平台对应一个插件脚本文件，实现 BaseBot 的抽象方法。
已注册的插件通过 bot_loader 自动发现。
"""

from worker.bot.plugins.cursor_bot import CursorBot
from worker.bot.plugins.windsurf_bot import WindsurfBot

__all__ = ["CursorBot", "WindsurfBot"]
