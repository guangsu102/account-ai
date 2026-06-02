"""路由清单与前后端接口契约检查。"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import re

from fastapi.routing import APIRoute

from master.api.route_registry import ADMIN_ROUTE_OWNERS
from master.main import app

SNAPSHOT_PATH = Path(__file__).with_name("route_contract_snapshot.json")


def _normalized_routes() -> list[str]:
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


def _load_snapshot() -> list[str]:
    payload = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    return sorted(payload.get("routes", []))


def _format_diff(expected: list[str], actual: list[str]) -> str:
    expected_set = set(expected)
    actual_set = set(actual)
    missing = sorted(expected_set - actual_set)
    extra = sorted(actual_set - expected_set)
    return (
        "Route contract diff:\n"
        f"  missing_in_backend={missing or '[]'}\n"
        f"  extra_in_backend={extra or '[]'}\n"
        f"  snapshot_file={SNAPSHOT_PATH}"
    )


def test_routes_do_not_register_duplicate_paths() -> None:
    routes = _normalized_routes()
    duplicated = {route: count for route, count in Counter(routes).items() if count > 1}

    assert duplicated == {}, f"duplicate route registrations found: {duplicated}"


def _route_path(route_id: str) -> str:
    return route_id.split(" ", 1)[1] if " " in route_id else route_id


def _normalize_dynamic_segments(path: str) -> str:
    parts = []
    for part in path.split("/"):
        if not part:
            parts.append(part)
            continue
        if re.fullmatch(r"\{[^}]+\}", part) or re.fullmatch(r"\$\{[^}]+\}", part):
            parts.append("{}")
        else:
            parts.append(part)
    return "/".join(parts)


def test_route_contract_matches_snapshot() -> None:
    snapshot_routes = _load_snapshot()
    actual_routes = _normalized_routes()

    assert actual_routes == snapshot_routes, _format_diff(snapshot_routes, actual_routes)


def test_frontend_and_backend_api_contract_paths_align() -> None:
    frontend_dir = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api"
    backend_paths = {
        _normalize_dynamic_segments(_route_path(route))
        for route in _normalized_routes()
    }

    frontend_paths: set[str] = set()
    for file_path in frontend_dir.glob("*.ts"):
        text = file_path.read_text(encoding="utf-8")
        for match in re.finditer(r'(["`])((?:/api/v1|/internal|/v1)/[^"`\s]+)\1', text):
            frontend_paths.add(_normalize_dynamic_segments(match.group(2)))

    missing_in_backend = sorted(path for path in frontend_paths if path not in backend_paths)
    assert missing_in_backend == [], f"frontend paths missing in backend routes: {missing_in_backend}"


def test_admin_routes_have_single_owner() -> None:
    admin_routes = [
        _route_path(route)
        for route in _normalized_routes()
        if _route_path(route).startswith("/api/v1/admin/")
    ]
    missing_owner = sorted(path for path in admin_routes if path not in ADMIN_ROUTE_OWNERS)
    assert missing_owner == [], f"admin routes missing owner mapping: {missing_owner}"

    owner_counts = Counter(ADMIN_ROUTE_OWNERS.keys())
    duplicated_owners = [path for path, count in owner_counts.items() if count > 1]
    assert duplicated_owners == [], f"admin routes have duplicated owner mappings: {duplicated_owners}"
