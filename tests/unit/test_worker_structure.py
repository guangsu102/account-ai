"""单元测试：Worker 模块结构验证。"""
import importlib
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


@pytest.mark.parametrize(
    "rel_path",
    [
        "worker/__init__.py",
        "worker/main.py",
        "worker/bot/__init__.py",
        "worker/bot/base_bot.py",
        "worker/bot/models.py",
        "worker/bot/bot_loader.py",
        "worker/bot/proxy_manager.py",
        "worker/bot/plugins/__init__.py",
        "worker/bot/plugins/cursor_bot.py",
        "worker/bot/plugins/windsurf_bot.py",
        "worker/utils/__init__.py",
        "worker/utils/logging.py",
        "worker/utils/imap_client.py",
    ],
)
def test_worker_files_exist(rel_path: str) -> None:
    assert os.path.exists(os.path.join(_ROOT, rel_path)), rel_path


def test_worker_plugins_import_and_platform_keys() -> None:
    plugins_dir = os.path.join(_ROOT, "worker/bot/plugins")
    bot_files = [
        f for f in os.listdir(plugins_dir)
        if f.endswith("_bot.py") and not f.startswith("_")
    ]

    assert bot_files, "未发现 worker bot 插件文件"

    seen_platform_keys: set[str] = set()
    for bf in bot_files:
        module_name = f"worker.bot.plugins.{bf[:-3]}"
        mod = importlib.import_module(module_name)
        for name in dir(mod):
            cls = getattr(mod, name, None)
            if isinstance(cls, type) and hasattr(cls, "platform_key") and cls.platform_key != "unknown":
                seen_platform_keys.add(cls.platform_key)

    assert "cursor" in seen_platform_keys
    assert "windsurf" in seen_platform_keys
