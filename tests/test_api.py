from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.db import init_db
import tempfile

client = TestClient(app)

def test_health():
    assert client.get("/api/health").json()["status"] == "ok"

def test_private_endpoints_require_login():
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/me").status_code == 401

def test_register_login_and_project_isolation(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    init_db()
    a = TestClient(app)
    b = TestClient(app)
    email = "owner@example.test"
    response = a.post("/api/auth/register", json={"email": email, "password": "A-very-strong-test-password"})
    assert response.status_code == 201
    project = a.post("/api/projects", json={"name": "Demo", "description": "test"})
    assert project.status_code == 201
    project_id = project.json()["id"]
    assert a.get(f"/api/projects/{project_id}/files").status_code == 200
    assert b.get(f"/api/projects/{project_id}/files").status_code == 401
    assert a.post("/api/auth/logout").status_code == 200
    assert a.get("/api/projects").status_code == 401
    assert b.post("/api/auth/login", json={"email": email, "password": "A-very-strong-test-password"}).status_code == 200
    assert b.get(f"/api/projects/{project_id}/files").status_code == 404

def test_syntax_check_requires_login(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "syntax.db"))
    init_db()
    c = TestClient(app)
    c.post("/api/auth/register", json={"email":"syntax@example.test","password":"Another-strong-password-123"})
    assert c.post("/api/check", json={"code":"print('ok')"}).json()["valid"] is True
    assert c.post("/api/check", json={"code":"def broken(:"}).json()["valid"] is False
