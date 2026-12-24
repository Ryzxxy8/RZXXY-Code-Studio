import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app.config import settings
from app.execution import execute, profiles, Job
from worker.main import app
from worker.metrics import record

def test_public_execution_remains_closed(monkeypatch):
    monkeypatch.setattr(settings, "production", True)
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
