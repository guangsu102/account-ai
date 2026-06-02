"""集成测试：API 端点验证 (Phase 1 Task 4)。"""
import sys
import os

# 动态计算项目根目录（向上两级）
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
def test_api_smoke():
    status, body = req("GET", "/api/v1/accounts/fetch", params={"platform": "cursor"})
    assert status in (404, 200)

    status, body = req("GET", "/api/v1/accounts/fetch", params={"platform": "windsurf"})
    assert status in (404, 200)

    with pytest.raises(Exception):
        req("GET", "/api/v1/accounts/fetch", params={"platform": "nonexistent"})

    status, body = req("GET", "/api/v1/tasks")
    assert status == 200
    assert body["data"]["total"] >= 0

    status, body = req("GET", "/api/v1/tasks", params={"platform": "cursor"})
    assert status == 200
    assert body["data"]["total"] >= 0
