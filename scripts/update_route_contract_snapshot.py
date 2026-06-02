"""更新路由契约快照。

用法:
    python scripts/update_route_contract_snapshot.py

可选参数:
    --check   只校验快照是否最新，不写入文件
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.routing import APIRoute

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "tests" / "unit" / "route_contract_snapshot.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ensure_route_import_dependencies() -> None:
    """Allow route collection on machines without the PostgreSQL async driver."""
    for module_name in (
        "asyncpg",
        "docker",
        "docker.models",
        "docker.models.containers",
        "arq",
        "arq.connections",
        "apscheduler",
        "apscheduler.schedulers",
        "apscheduler.schedulers.asyncio",
    ):
        try:
            __import__(module_name)
        except ModuleNotFoundError:
            sys.modules[module_name] = MagicMock()


def collect_routes() -> list[str]:
    _ensure_route_import_dependencies()
    from master.main import app

    routes: list[str] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = route.path
        if path == "/openapi.json" or path.startswith("/docs") or path.startswith("/redoc"):
            continue
        for method in sorted(route.methods or []):
            if method in {"HEAD", "OPTIONS"}:
                continue
            routes.append(f"{method} {path}")
    return sorted(routes)


def load_snapshot() -> list[str]:
    payload = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    return sorted(payload.get("routes", []))


def write_snapshot(routes: list[str]) -> None:
    SNAPSHOT_PATH.write_text(
        json.dumps({"routes": routes}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Update route contract snapshot")
    parser.add_argument("--check", action="store_true", help="only verify snapshot is up to date")
    args = parser.parse_args()

    routes = collect_routes()
    current = load_snapshot() if SNAPSHOT_PATH.exists() else []

    if routes == current:
        print(f"Snapshot is up to date: {SNAPSHOT_PATH}")
        return 0

    missing = sorted(set(current) - set(routes))
    extra = sorted(set(routes) - set(current))
    print("Route snapshot drift detected.")
    print(f"Missing in backend: {missing or []}")
    print(f"Extra in backend: {extra or []}")
    print(f"Snapshot file: {SNAPSHOT_PATH}")

    if args.check:
        return 1

    write_snapshot(routes)
    print(f"Snapshot updated: {SNAPSHOT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
