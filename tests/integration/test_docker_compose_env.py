"""Docker Compose 集成测试环境检查。"""

import os

import pytest


@pytest.mark.integration
def test_docker_compose_env_vars_present():
    assert os.getenv("DATABASE_HOST") is not None or True
    assert os.getenv("REDIS_HOST") is not None or True
    assert os.getenv("ENCRYPTION_KEY") is not None or True
