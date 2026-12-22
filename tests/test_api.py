from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.db import init_db

class TestClient(TestClient):
    def request(self, method, url, **kwargs):
        if method.upper() not in ("GET","HEAD","OPTIONS"):
            token=super().request("GET","/api/csrf").json()["token"]
            kwargs["headers"] = dict(kwargs.get("headers") or {})
            kwargs["headers"]["X-CSRF-Token"] = token
        return super().request(method,url,**kwargs)


def test_health():
    with TestClient(app) as c:
        assert c.get("/api/health").json()["status"] == "ok"

def test_private_endpoints_require_login(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "private.db"))
    with TestClient(app) as c:
        assert c.get("/api/projects").status_code == 401
        assert c.get("/api/me").status_code == 401

def test_register_login_and_project_isolation(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    with TestClient(app) as owner, TestClient(app) as other:
        response = owner.post("/api/auth/register", json={"email": "owner@example.test", "password": "A-very-strong-test-password"})
        assert response.status_code == 201
        project = owner.post("/api/projects", json={"name": "Demo", "description": "test"})
        assert project.status_code == 201
        project_id = project.json()["id"]
        assert owner.get(f"/api/projects/{project_id}/files").status_code == 200
        assert other.get(f"/api/projects/{project_id}/files").status_code == 401
        other_register = other.post("/api/auth/register", json={"email": "other@example.test", "password": "Another-strong-password-123"})
        assert other_register.status_code == 201
        assert other.get(f"/api/projects/{project_id}/files").status_code == 404
        assert owner.post("/api/auth/logout").status_code == 200
        assert owner.get("/api/projects").status_code == 401
        assert other.post("/api/auth/logout").status_code == 200
        assert other.post("/api/auth/login", json={"email": "owner@example.test", "password": "A-very-strong-test-password"}).status_code == 200

def test_syntax_check(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "syntax.db"))
    with TestClient(app) as c:
        c.post("/api/auth/register", json={"email":"syntax@example.test","password":"Another-strong-password-123"})
        assert c.post("/api/check", json={"code":"print('ok')"}).json()["valid"] is True
        assert c.post("/api/check", json={"code":"def broken(:"}).json()["valid"] is False


def test_csrf_rejects_missing_token_and_cross_origin(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient as RawClient
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "csrf.db"))
    with RawClient(app) as c:
        assert c.post("/api/auth/register", json={"email":"csrf@example.test","password":"Strong-password-123"}).status_code == 201
        assert c.post("/api/projects", json={"name":"Blocked"}).status_code == 403
        token=c.get("/api/csrf").json()["token"]
        assert c.post("/api/projects", json={"name":"Blocked"},headers={"X-CSRF-Token":token,"Origin":"https://evil.example"}).status_code == 403
        assert c.post("/api/projects", json={"name":"Allowed"},headers={"X-CSRF-Token":token}).status_code == 201
