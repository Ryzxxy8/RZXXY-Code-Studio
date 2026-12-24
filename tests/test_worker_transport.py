import pytest
from app.config import settings
from app.execution import worker_configured

@pytest.mark.parametrize("url,allowed", [
    ("http://worker.internal",False),
    ("https://worker.internal",True),
    ("https://user:pass@worker.internal",False),
    ("https://worker.internal?token=abc",False),
    ("file:///tmp/worker",False),
])
def test_production_worker_transport(monkeypatch,url,allowed):
    monkeypatch.setattr(settings,"production",True)
    monkeypatch.setattr(settings,"worker_token","a"*40)
    monkeypatch.setattr(settings,"worker_url",url)
    assert worker_configured() is allowed
