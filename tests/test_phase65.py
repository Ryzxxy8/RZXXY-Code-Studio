import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app.config import settings
from app.execution import execute, profiles, Job
from worker.main import app
from worker.metrics import record

@pytest.mark.parametrize("production", [True, False])
def test_public_execution_remains_closed(monkeypatch, production):
    monkeypatch.setattr(settings, "production", production)
    monkeypatch.setattr(settings, "worker_url", "https://worker.example")
    monkeypatch.setattr(settings, "worker_token", "a"*40)
    assert not profiles({"id": 1})["enabled"]
    with pytest.raises(HTTPException) as error:
        execute(Job(code="print(1)"), {"id": 1})
    assert error.value.status_code == 503

def test_metrics_fail_closed_and_do_not_expose_token(monkeypatch):
    monkeypatch.delenv("RZXXY_METRICS_TOKEN", raising=False)
    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 401
        token = "metrics-token-" + "v"*40
        monkeypatch.setenv("RZXXY_METRICS_TOKEN", token)
        assert client.get("/metrics", headers={"Authorization": "Bearer invalid"}).status_code == 401
        record("runtime_unavailable")
        response = client.get("/metrics", headers={"Authorization": "Bearer "+token})
        assert response.status_code == 200
        assert 'rzxxy_worker_events_total{event="runtime_unavailable"}' in response.text
        assert token not in response.text
    with pytest.raises(ValueError):
        record("user_code_cannot_be_a_label")

@pytest.mark.parametrize("production", [True, False])
def test_public_http_routes_are_closed_under_misconfiguration(monkeypatch, tmp_path, production):
    from app.main import app as public_app
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "closed.db"))
    monkeypatch.setattr(settings, "production", False)
    monkeypatch.setattr(settings, "enable_docker_runner", True)
    monkeypatch.setattr(settings, "worker_url", "https://worker.example")
    monkeypatch.setattr(settings, "worker_token", "a"*40)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr("app.limits.consume", lambda *args: True)
    with TestClient(public_app) as client:
        assert client.post("/api/auth/register", json={"email":"phase65@example.test","password":"Strong-passphrase-test"}).status_code == 201
        token=client.get("/api/csrf").json()["token"]
        monkeypatch.setattr(settings, "production", production)
        for path in ("/api/run", "/api/execution/run"):
            response=client.post(path,json={"code":"print(1)"},headers={"X-CSRF-Token":token})
            assert response.status_code == 503
            assert response.json()["detail"] == "Public execution disabled"
            anonymous=TestClient(public_app)
            anonymous.cookies.set("rzxxy_csrf",token)
            assert anonymous.post(path,json={"code":"print(1)"},headers={"X-CSRF-Token":token}).status_code in (401,403)
        assert client.get("/api/execution/profiles").json()["enabled"] is False
        monkeypatch.setattr(settings, "production", False)

@pytest.mark.parametrize("failure", ["nonzero", "timeout", "linger", "inspect_error"])
def test_uncertain_cleanup_quarantines_worker(monkeypatch, tmp_path, failure):
    import io
    import subprocess
    from unittest.mock import Mock
    import worker.main as worker
    import worker.quarantine as q
    monkeypatch.setattr(q, "_failed", False)
    monkeypatch.setattr(q, "MARKER", tmp_path / "quarantine")
    monkeypatch.setenv("RZXXY_WORKER_TOKEN","a"*40)
    monkeypatch.setenv("RZXXY_IMAGE_STANDARD","python@sha256:"+"a"*64)
    monkeypatch.setattr(worker,"runtime_args",lambda: [])
    proc=Mock(stdin=io.BytesIO(),stdout=io.BytesIO(),stderr=io.BytesIO(),returncode=0)
    proc.wait.return_value=0
    proc.poll.return_value=0
    launch=Mock(return_value=proc)
    monkeypatch.setattr(worker.subprocess,"Popen",launch)
    def docker(args, **kwargs):
        if args[1] == "rm":
            if failure == "timeout":
                raise subprocess.TimeoutExpired(args,5)
            return subprocess.CompletedProcess(args,1 if failure=="nonzero" else 0,b"",b"daemon error")
        if failure == "inspect_error":
            raise subprocess.CalledProcessError(1,args)
        return subprocess.CompletedProcess(args,0,b"still here" if failure=="linger" else b"",b"")
    monkeypatch.setattr(worker.subprocess,"run",docker)
    c=TestClient(worker.app)
    headers={"Authorization":"Bearer "+"a"*40}
    assert c.post("/run",json={"code":"print(1)"},headers=headers).status_code==503
    assert q.MARKER.exists()
    assert c.get("/ready").status_code==503
    assert c.post("/run",json={"code":"print(2)"},headers=headers).status_code==503
    assert launch.call_count==1

def test_persisted_quarantine_blocks_fresh_process(monkeypatch,tmp_path):
    import worker.quarantine as q
    monkeypatch.setattr(q,"_failed",False)
    monkeypatch.setattr(q,"MARKER",tmp_path/"quarantine")
    q.MARKER.touch()
    assert TestClient(app).get("/ready").status_code==503

def test_scoped_cleanup_rejects_unexpected_container(monkeypatch):
    from worker import reconcile
    own="a"*64
    monkeypatch.setattr(reconcile,"managed_ids",lambda:[own,"b"*64])
    def unexpected(*args,**kwargs):
        pytest.fail("Must not delete other workloads")
    monkeypatch.setattr(reconcile.subprocess,"run",unexpected)
    with pytest.raises(ValueError):
        reconcile.reconcile(drained=True,expected_id=own)

def test_reconcile_verifies_absence(monkeypatch):
    from worker import reconcile
    own="a"*64
    monkeypatch.setattr(reconcile,"managed_ids",lambda:[own])
    monkeypatch.setattr(reconcile.subprocess,"run",lambda *args,**kwargs:None)
    with pytest.raises(RuntimeError):
        reconcile.reconcile(drained=True,expected_id=own)

def test_restart_never_clears_quarantine_on_failed_reconciliation(monkeypatch,tmp_path):
    import worker.restart as restart
    monkeypatch.setattr(restart,"LOCK_PATH",str(tmp_path/"lock"))
    def fail(*args,**kwargs):
        raise RuntimeError("cleanup failed")
    def unexpected():
        pytest.fail("Quarantine cannot clear after failed reconciliation")
    monkeypatch.setattr(restart,"reconcile",fail)
    monkeypatch.setattr(restart,"clear_after_reconcile",unexpected)
    with pytest.raises(RuntimeError):
        restart.main()
