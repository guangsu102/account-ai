"""Worker Bot 自动化核心.

导出 BaseBot 基类、BrowserProfile 模型和插件加载器。
"""

from worker.bot.base_bot import BaseBot
from worker.bot.models import BrowserProfile

__all__ = ["BaseBot", "BrowserProfile"]
