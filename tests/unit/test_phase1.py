"""单元测试：Phase 1 全任务验证。"""
import sys
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import json
from urllib.request import urlopen, Request

import pytest

API_KEY = "changeme_your_secure_api_key_here"
BASE = os.getenv("TEST_API_BASE", "http://127.0.0.1:8000")


def req(method, path, body=None, params=None):
    url = BASE + path
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    data = json.dumps(body).encode() if body else None
    headers = {"X-Api-Key": API_KEY, "Content-Type": "application/json"}
    req = Request(url, data=data, headers=headers, method=method)
    with urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read())


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="set RUN_INTEGRATION_TESTS=1 to enable networked tests")
def test_phase1_smoke():
    results = []

    def check(name, method, path, body=None, params=None, expect_code=None, expect_keys=None):
        try:
            status, body_r = req(method, path, body, params)
        except Exception as exc:
            results.append((name, False))
            pytest.fail(f"{name} 请求失败: {exc}")
        ok = True
        if expect_code and status != expect_code:
            ok = False
        if expect_keys and isinstance(body_r, dict):
            for k in expect_keys:
                if k not in body_r:
                    ok = False
        results.append((name, ok))
        assert ok, f"{name} failed with status={status}, body={body_r}"
        return status, body_r

    # ===== Task 1: 工程结构 =====
    checks = [
        ("master/api/ exists", os.path.isdir, "master/api"),
        ("master/core/ exists", os.path.isdir, "master/core"),
        ("master/models/ exists", os.path.isdir, "master/models"),
        ("master/services/ exists", os.path.isdir, "master/services"),
        ("worker/bot/ exists", os.path.isdir, "worker/bot"),
        ("requirements.txt exists", os.path.isfile, "requirements.txt"),
    ]
    for name, check_fn, rel_path in checks:
        path = os.path.join(_ROOT, rel_path)
        ok = check_fn(path)
        results.append((name, ok))
        assert ok, path

    # ===== Task 2: docker-compose =====
    compose_path = os.path.join(_ROOT, "docker-compose.yml")
    with open(compose_path, encoding="utf-8") as f:
        compose = f.read()
    for name, ok in [
        ("PostgreSQL service", "postgres:" in compose),
        ("Redis service", "redis:" in compose),
        ("持久化卷 postgres_data", "postgres_data:" in compose),
        ("持久化卷 redis_data", "redis_data:" in compose),
        ("healthcheck postgres", "pg_isready" in compose),
        ("healthcheck redis", "redis-cli ping" in compose),
    ]:
        results.append((name, ok))
        assert ok, name

    # ===== Task 4: OpenAPI =====
    check("GET /platforms (200)", "GET", "/api/v1/platforms", expect_code=200, expect_keys=["code", "data", "platforms"])
    check("GET /platforms cursor/windsurf", "GET", "/api/v1/platforms", expect_code=200)

    _, body = req("GET", "/api/v1/platforms")
    platforms = body.get("data", {}).get("platforms", [])
    has_cursor = any(p["platform_key"] == "cursor" for p in platforms)
    has_windsurf = any(p["platform_key"] == "windsurf" for p in platforms)
    ok = has_cursor and has_windsurf
    results.append(("平台种子数据 cursor/windsurf", ok))
    assert ok, f"cursor={has_cursor}, windsurf={has_windsurf}"

    check("POST /tasks platform=cursor (201)", "POST", "/api/v1/tasks",
          body={"platform": "cursor", "quantity": 1}, expect_code=201, expect_keys=["code", "task_ids"])
    check("POST /tasks platform=windsurf (201)", "POST", "/api/v1/tasks",
          body={"platform": "windsurf", "quantity": 1}, expect_code=201)
    check("POST /tasks 无platform (422)", "POST", "/api/v1/tasks",
          body={"quantity": 1}, expect_code=422)
    check("POST /tasks 无效platform (400)", "POST", "/api/v1/tasks",
          body={"platform": "invalid_platform", "quantity": 1}, expect_code=400)
    check("GET /tasks", "GET", "/api/v1/tasks", expect_code=200, expect_keys=["code", "total", "items"])
    check("GET /tasks?platform=cursor", "GET", "/api/v1/tasks",
          params={"platform": "cursor"}, expect_code=200)
    check("GET /accounts/fetch platform=cursor (404-no account)", "GET", "/api/v1/accounts/fetch",
          params={"platform": "cursor"}, expect_code=404)
    check("GET /accounts/fetch 无效platform (400)", "GET", "/api/v1/accounts/fetch",
          params={"platform": "nonexistent"}, expect_code=400)
    check("GET /docs Swagger UI", "GET", "/docs", expect_code=200)
