"""集成测试：导入验证。"""
import sys
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from master.core.config import settings


def test_import_config_available():
    assert isinstance(settings.api_key, str)
    assert settings.api_key
