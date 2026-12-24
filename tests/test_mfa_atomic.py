from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi import HTTPException
from app.config import settings
from app.db import connect, init_db
from app.mfa import init_mfa, require_factor, digest
from app.security import hash_password

def test_recovery_code_atomic_consumption(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "atomic.db"))
    init_db()
    init_mfa()
    code = "one-time-recovery-code"
    with connect() as db:
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES(?,?)",
                         ("atomic@example.com", hash_password("strong-password-123"))).lastrowid
        db.execute("INSERT INTO mfa(user_id,secret,enabled) VALUES(?,?,1)",
                   (uid, "JBSWY3DPEHPK3PXP",))
        db.execute("INSERT INTO mfa_codes VALUES(?,?)", (uid, digest(code)))
    barrier = Barrier(2)
    def attempt():
        barrier.wait(timeout=5)
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                require_factor(db, uid, code)
            return True
        except HTTPException as exc:
            assert exc.status_code == 401
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(results) == [False, True]
