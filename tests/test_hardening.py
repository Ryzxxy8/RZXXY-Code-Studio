import pytest
from app.config import settings
from app.limits import consume
from app.services.runner import run_python, RunnerUnavailable

def test_rate_limit(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,"database_path",str(tmp_path/"limits.db"))
    assert consume("login",2,3600)
    assert consume("login",2,3600)
    assert not consume("login",2,3600)
    assert consume("other",2,3600)

def test_runner_disabled(monkeypatch):
    monkeypatch.setattr(settings,"enable_docker_runner",False)
    with pytest.raises(RunnerUnavailable): run_python("print(1)")

def test_production_runner_fails_closed(monkeypatch):
    monkeypatch.setattr(settings,"production",True)
    monkeypatch.setattr(settings,"enable_docker_runner",True)
    with pytest.raises(RunnerUnavailable): run_python("print(1)")
