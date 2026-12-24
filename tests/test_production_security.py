import os
import pytest
from app.config import settings
from app.limits import consume
from fastapi import HTTPException
from app.execution import execute, Job
from worker.reconcile import reconcile

def test_missing_redis_fails_closed(monkeypatch):
    monkeypatch.setattr(settings,"production",True)
    monkeypatch.setattr(settings,"redis_url","")
    with pytest.raises(HTTPException) as exc:
        consume("test",1)
    assert exc.value.status_code==503

def test_production_execution_blocked(monkeypatch):
    monkeypatch.setattr(settings,"production",True)
    with pytest.raises(HTTPException) as exc:
        execute(Job(code="print(1)"),{"id":1})
    assert exc.value.status_code==503

def test_reconcile_requires_drain():
    with pytest.raises(ValueError):
        reconcile()

@pytest.mark.skipif(not os.getenv("RZXXY_TEST_REDIS"),reason="Requires Redis service")
def test_shared_quota(monkeypatch):
    import uuid
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(settings,"redis_url",os.environ["RZXXY_TEST_REDIS"])
    key=uuid.uuid4().hex
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda _:consume(key,3),range(12)))
    assert sum(results)==3
