"""Bot 插件动态加载器.

根据 platform_key 自动加载对应的 Bot 类。
支持从 worker/bot/plugins/ 目录扫描注册的所有插件。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Type

if TYPE_CHECKING:
    from worker.bot.base_bot import BaseBot

# 已注册的插件映射表
# key: platform_key (与 platform_configs.platform_key 一致)
# value: Bot 类 (BaseBot 的子类)
_REGISTERED_BOTS: dict[str, Type["BaseBot"]] = {}


def register_bot(bot_class: Type["BaseBot"]) -> Type["BaseBot"]:
    """装饰器：注册一个 Bot 插件.

    Args:
        bot_class: 继承自 BaseBot 的平台 Bot 类

    Returns:
        原类引用

    Example:
        @register_bot
        class CursorBot(BaseBot):
            platform_key = "cursor"
            ...
    """
    key = getattr(bot_class, "platform_key", None)
    if not key:
        raise ValueError(f"{bot_class.__name__} must define platform_key")
    _REGISTERED_BOTS[key] = bot_class
    return bot_class


def get_bot_class(platform_key: str) -> Type["BaseBot"]:
    """根据 platform_key 查找 Bot 类.

    Args:
        platform_key: 平台标识 (如 "cursor", "windsurf")

    Returns:
        对应的 Bot 类

    Raises:
        KeyError: 平台未注册
    """
    if platform_key not in _REGISTERED_BOTS:
        available = list(_REGISTERED_BOTS.keys())
        raise KeyError(
            f"Platform '{platform_key}' not registered. "
            f"Available platforms: {available}"
        )
    return _REGISTERED_BOTS[platform_key]


def load_bot(
    platform_key: str,
    **init_kwargs: Any,
) -> "BaseBot":
    """动态加载并实例化 Bot.

    Args:
        platform_key: 平台标识
        **init_kwargs: 传递给 Bot.__init__ 的参数

    Returns:
        Bot 实例
    """
    bot_cls = get_bot_class(platform_key)
    return bot_cls(**init_kwargs)


def list_registered_platforms() -> list[str]:
    """返回所有已注册的 platform_key."""
    return list(_REGISTERED_BOTS.keys())


# ── 自动注册扫描 ─────────────────────────────────────────

def _scan_plugins() -> None:
    """启动时自动扫描 plugins 目录并导入，触发 @register_bot 装饰器."""
    import importlib
    import os
    import sys

    plugins_dir = os.path.join(os.path.dirname(__file__), "plugins")
    if not os.path.isdir(plugins_dir):
        return

    for filename in os.listdir(plugins_dir):
        if filename.endswith("_bot.py") and not filename.startswith("_"):
            module_name = f"worker.bot.plugins.{filename[:-3]}"
            if module_name not in sys.modules:
                try:
                    importlib.import_module(module_name)
                except Exception:
                    pass


# 启动时执行扫描
_scan_plugins()
