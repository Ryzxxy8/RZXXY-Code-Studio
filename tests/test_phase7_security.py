"""Phase 7 gateway locks, privacy and inherited TLS policy regression checks."""
from contextlib import suppress
import http.client
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

import pytest


DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def test_production_tls_and_execution_policy_preserved():
    # Production is a separate direct-TLS profile. Do not mistake staging
    # gateway tests for production terminal namespace enforcement.
    conf = (DEPLOY / "nginx.production.conf").read_text()
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in conf
    assert "ssl_session_tickets off;" in conf
    assert "ssl_reject_handshake on;" in conf
    assert "location ~ ^/api/(execution/)?run/?$ { return 503; }" in conf
    assert "access_log /dev/stdout safe_json;" in conf
    log = next(line for line in conf.splitlines() if line.startswith("log_format "))
    for field in ("$request_uri", "$request_body", "$http_authorization", "$http_cookie"):
        assert field not in log


def _docker(*args, check=True, timeout=120):
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=check, timeout=timeout
    )


def _request(port, path, method="GET", headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


@pytest.fixture(scope="module")
def staging_gateway():
    available = shutil.which("docker")
    if available:
        try:
            available = _docker("info", check=False, timeout=15).returncode == 0
        except (OSError, subprocess.SubprocessError):
            available = False
    if not available:
        if os.getenv("GITHUB_ACTIONS") == "true":
            pytest.fail("Docker is required for Phase 7 gateway tests in GitHub CI")
        pytest.skip("Local Docker daemon unavailable")

    suffix = uuid.uuid4().hex[:12]
    network = "rzx-phase7-" + suffix
    backend = "rzx-phase7-backend-" + suffix
    gateway = "rzx-phase7-gateway-" + suffix
    try:
        _docker("network", "create", network)
        _docker("run", "-d", "--name", backend, "--network", network,
                "--network-alias", "backend", "python:3.12-alpine",
                "python", "-m", "http.server", "8000")
        _docker("run", "-d", "--name", gateway, "--network", network,
                "-p", "127.0.0.1::8080",
                "-v", str(DEPLOY / "nginx.conf") + ":/etc/nginx/conf.d/default.conf:ro",
                "nginx:alpine")
        _docker("exec", gateway, "nginx", "-t")
        port = int(_docker("port", gateway, "8080/tcp").stdout.strip().rsplit(":", 1)[1])
        for _ in range(30):
            try:
                if _request(port, "/") == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(1)
        else:
            pytest.fail("Staging gateway did not become ready")
        yield port, gateway, backend
    finally:
        with suppress(OSError, subprocess.SubprocessError):
            _docker("rm", "-f", gateway, backend, check=False, timeout=30)
        with suppress(OSError, subprocess.SubprocessError):
            _docker("network", "rm", network, check=False, timeout=30)


@pytest.mark.parametrize("path", [
    "/api/run", "/api/run/", "/api/execution/run", "/api/execution/run/",
    "/api/terminal", "/api/terminal/", "/api/terminal/ws",
    "/api/terminal/packages", "/api/terminal/capabilities",
    "/api/terminal/future", "/api//terminal/ws", "/api/%74erminal/ws",
    "/api/terminal%2fpackages", "/api/x/../terminal/ws",
    "/api/TERMINAL/ws", "/api/terminal;dummy/ws",
])
@pytest.mark.parametrize("method", ["GET", "POST", "HEAD", "OPTIONS"])
def test_gateway_blocks_all_methods(staging_gateway, path, method):
    port, _, _ = staging_gateway
    assert _request(port, path, method) == 503


def test_gateway_rejects_upgrade_and_metrics(staging_gateway):
    port, _, _ = staging_gateway
    headers = {
        "Connection": "Upgrade", "Upgrade": "websocket",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": "ZHVtbXktZHVtbXktZHVtbQ==",
    }
    assert _request(port, "/api/terminal/ws", headers=headers) == 503
    assert _request(port, "/", headers=headers) == 503
    assert _request(port, "/metrics") == 404
    assert _request(port, "/") == 200


def test_gateway_privacy_and_no_upstream_forwarding(staging_gateway):
    port, gateway, backend = staging_gateway
    canary = "dummy-phase7-private-" + uuid.uuid4().hex
    path = "/api/terminal/packages?dummy=" + canary
    assert _request(port, path, "POST", {
        "Authorization": "Bearer " + canary,
        "Cookie": "dummy=" + canary,
        "Content-Type": "text/plain",
    }, canary.encode()) == 503
    # The root request exercises safe access logging without a denied location.
    assert _request(port, "/?dummy=" + canary) == 200
    gateway_logs = _docker("logs", gateway)
    assert canary not in gateway_logs.stdout + gateway_logs.stderr
    backend_logs = _docker("logs", backend)
    assert "/api/terminal/packages" not in backend_logs.stdout + backend_logs.stderr
