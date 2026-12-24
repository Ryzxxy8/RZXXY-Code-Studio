import pytest
from worker.runtime import runtime_args, RuntimeUnavailable
from unittest.mock import patch, Mock

def test_production_no_docker_fallback(monkeypatch):
    monkeypatch.setenv("RZXXY_PRODUCTION","true")
    monkeypatch.setenv("RZXXY_RUNTIME","docker")
    with pytest.raises(RuntimeUnavailable):
        runtime_args()

def test_kata_selection(monkeypatch):
    monkeypatch.setenv("RZXXY_RUNTIME","kata")
    with patch("worker.runtime.subprocess.run",return_value=Mock(stdout='{"kata":{}}')):
        assert runtime_args()==["--runtime","kata"]

def test_missing_kata(monkeypatch):
    monkeypatch.setenv("RZXXY_RUNTIME","kata")
    with patch("worker.runtime.subprocess.run",return_value=Mock(stdout='{"runc":{}}')):
        with pytest.raises(RuntimeUnavailable):
            runtime_args()
