from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
client = TestClient(app)
def test_health():
    r=client.get('/api/health'); assert r.status_code==200 and r.json()['status']=='ok'
def test_home():
    r=client.get('/'); assert r.status_code==200 and 'RZXXY Code Studio' in r.text
def test_runner_off_by_default():
    old=settings.enable_docker_runner; settings.enable_docker_runner=False
    try: assert client.post('/api/run',json={'code':"print('hi')"}).status_code==503
    finally: settings.enable_docker_runner=old
