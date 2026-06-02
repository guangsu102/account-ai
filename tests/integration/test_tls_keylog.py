"""TLS keylog 连接检查。"""

import os
import socket
import ssl

import pytest


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_NETWORK_TESTS") != "1", reason="set RUN_NETWORK_TESTS=1 to enable networked tests")
@pytest.mark.parametrize(
    "host,port",
    [
        ("server.codeium.com", 443),
        ("server.self-serve.windsurf.com", 443),
        ("unleash.codeium.com", 443),
    ],
)
def test_ssl_with_keylog(host: str, port: int) -> None:
    """Connect with SSLKEYLOGFILE enabled and capture the negotiated TLS version."""
    keylog_path = os.path.join(os.environ.get("TEMP", "."), "ssl_keylog.txt")
    ctx = ssl.create_default_context()
    os.environ["SSLKEYLOGFILE"] = keylog_path

    result = {"host": host, "tls_version": None, "cipher": None, "keylog_exists": False}

    try:
        with socket.create_connection((host, port), timeout=5) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                result["tls_version"] = ssock.version()
                result["cipher"] = ssock.cipher()

        if os.path.exists(keylog_path):
            with open(keylog_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            relevant = [line for line in lines if host in line]
            result["keylog_exists"] = True
            result["keylog_entries"] = len(relevant)
            if relevant:
                result["keylog_sample"] = relevant[0].strip()
    except Exception as exc:
        result["error"] = str(exc)

    assert "error" not in result, result.get("error")
    assert result["tls_version"]
    assert result["cipher"]
