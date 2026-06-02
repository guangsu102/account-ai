"""Master Node - 主控节点入口包."""
from __future__ import annotations

import importlib

# 惰性导入，避免在非 docker 环境下（如单元测试）触发 docker SDK 依赖
_modules = {
    "Settings": "master.core.config",
    "DatabaseSession": "master.core.database",
}


def __getattr__(name: str):
    if name in _modules:
        mod = importlib.import_module(_modules[name])
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return list(__all__) + list(_modules.keys())


__all__ = ["Settings", "DatabaseSession"]