from fastapi.testclient import TestClient
from worker.main import app as worker
from app.execution import Job
from pydantic import ValidationError
import pytest

def test_worker_auth(monkeypatch):
    monkeypatch.setenv("RZXXY_WORKER_TOKEN","a"*40)
    c=TestClient(worker)
    assert c.post("/run",json={"code":"print(1)"}).status_code==401

def test_worker_requires_pinned_image(monkeypatch):
    monkeypatch.setenv("RZXXY_WORKER_TOKEN","a"*40)
    monkeypatch.delenv("RZXXY_IMAGE_STANDARD",raising=False)
    c=TestClient(worker)
    assert c.post("/run",json={"code":"print(1)"},headers={"Authorization":"Bearer "+"a"*40}).status_code==503

def test_profile_allowlist():
    with pytest.raises(ValidationError):Job(code="print(1)",profile="arbitrary")
