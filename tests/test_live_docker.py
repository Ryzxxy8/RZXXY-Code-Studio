import os
import subprocess
import pytest
from fastapi.testclient import TestClient
from worker.main import app

pytestmark = pytest.mark.skipif(os.getenv("RZXXY_LIVE_DOCKER") != "1", reason="Requires dedicated Docker test host")

@pytest.fixture
def run_job(monkeypatch):
    monkeypatch.setenv("RZXXY_WORKER_TOKEN", "test-token-" + "a"*40)
    with TestClient(app) as client:
        def run(code, stdin=""):
            response = client.post("/run", json={"code":code,"stdin":stdin},
                                   headers={"Authorization":"Bearer test-token-"+"a"*40})
            assert response.status_code == 200, response.text
            return response.json()
        yield run
    remaining = subprocess.check_output(["docker","ps","-a","--filter","name=rzxxy-job-","--format","{{.Names}}"], text=True)
    assert not remaining.strip()

def test_execution_and_stdin(run_job):
    result = run_job("print(input().upper())", "hello")
    assert result["exit_code"] == 0
    assert result["stdout"].strip() == "HELLO"

def test_nonroot_readonly_and_limits(run_job):
    result = run_job("""import os, resource
assert os.getuid() != 0
assert resource.getrlimit(resource.RLIMIT_CORE) == (0,0)
assert resource.getrlimit(resource.RLIMIT_NOFILE) == (64,64)
try:
    open('/etc/worker-test','w')
except OSError:
    print('isolated')
else:
    raise AssertionError('unexpected write access')
""")
    assert result["exit_code"] == 0, result
    assert "isolated" in result["stdout"]

def test_network_namespace(run_job):
    result = run_job("import socket; print(sorted(name for _, name in socket.if_nameindex()))")
    assert result["exit_code"] == 0
    assert result["stdout"].strip() == "['lo']"

def test_timeout_and_output_bound(run_job):
    result = run_job("while True: pass")
    assert result["timed_out"] is True
    result = run_job("print('x'*30000)")
    assert len(result["stdout"]) <= 12000
