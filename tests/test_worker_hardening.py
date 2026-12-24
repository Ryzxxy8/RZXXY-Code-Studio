import pytest
from fastapi.testclient import TestClient
from worker.main import app

@pytest.mark.parametrize("image", ["python:latest", "python@sha256:abc", "--privileged@sha256:" + "a"*64, "python@sha256:" + "g"*64])
def test_invalid_image_rejected_before_docker(monkeypatch, image):
    monkeypatch.setenv("RZXXY_WORKER_TOKEN", "a"*40)
    monkeypatch.setenv("RZXXY_IMAGE_STANDARD", image)
    def unexpected(*args, **kwargs):
        pytest.fail("Docker must not start with invalid image")
    monkeypatch.setattr("worker.main.subprocess.Popen", unexpected)
    response = TestClient(app).post("/run", json={"code":"print(1)"}, headers={"Authorization":"Bearer "+"a"*40})
    assert response.status_code == 503
