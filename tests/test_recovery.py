from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app import recovery

def test_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,"database_path",str(tmp_path/"recovery.db"))
    monkeypatch.setattr(settings,"smtp_host","test")
    monkeypatch.setattr(settings,"smtp_from","test@example.com")
    sent=[]
    monkeypatch.setattr(recovery,"send",lambda email,purpose,token:sent.append(token))
    with TestClient(app) as c:
        assert c.post("/api/auth/register",json={"email":"test@example.com","password":"old-password-123"}).status_code==201
        headers={"X-CSRF-Token":c.get("/api/csrf").json()["token"]}
        assert c.post("/api/auth/verify/request",headers=headers).status_code==200
        assert c.post("/api/auth/verify/confirm",headers=headers,json={"token":sent[-1]}).status_code==200
        assert c.get("/api/me").json()["user"]["email_verified"]
        assert c.post("/api/auth/verify/confirm",headers=headers,json={"token":sent[-1]}).status_code==400
        assert c.post("/api/auth/reset/request",headers=headers,json={"email":"test@example.com"}).status_code==200
        assert c.post("/api/auth/reset/confirm",headers=headers,json={"token":sent[-1],"password":"new-password-123"}).status_code==200
        assert c.get("/api/me").status_code==401
        assert c.post("/api/auth/login",headers=headers,json={"email":"test@example.com","password":"new-password-123"}).status_code==200
