"""核心基础设施模块."""
from __future__ import annotations

import importlib

_modules = {
    "DockerScheduler": "master.core.docker_scheduler",
    "WorkerEnv": "master.core.docker_scheduler",
    "get_scheduler": "master.core.docker_scheduler",
}


def __getattr__(name: str):
    if name in _modules:
        mod = importlib.import_module(_modules[name])
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return list(__all__) + list(_modules.keys())


__all__ = [
    "DockerScheduler",
    "WorkerEnv",
    "get_scheduler",
]
