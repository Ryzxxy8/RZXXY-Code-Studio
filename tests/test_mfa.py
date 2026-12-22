from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.mfa import otp
import time

def test_mfa_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,"database_path",str(tmp_path/"mfa.db"))
    with TestClient(app) as c:
        credentials={"email":"mfa@example.com","password":"strong-password-123"}
        assert c.post("/api/auth/register",json=credentials).status_code==201
        h={"X-CSRF-Token":c.get("/api/csrf").json()["token"]}
        p={"password":credentials["password"]}
        s=c.post("/api/auth/mfa/setup",json=p,headers=h).json()["secret"]
        code=otp(s,int(time.time())//30)
        r=c.post("/api/auth/mfa/enable",json={**p,"code":code},headers=h)
        assert r.status_code==200
        recovery=r.json()["recovery_codes"][0]
        assert c.get("/api/me").status_code==401
        assert c.post("/api/auth/login",json=credentials,headers=h).status_code==401
        assert c.post("/api/auth/login",json={**credentials,"code":code},headers=h).status_code==401
        assert c.post("/api/auth/login",json={**credentials,"code":recovery},headers=h).status_code==200
        assert c.post("/api/auth/logout",headers=h).status_code==200
        assert c.post("/api/auth/login",json={**credentials,"code":recovery},headers=h).status_code==401
