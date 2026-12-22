import base64, hashlib, hmac, secrets, struct, time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.db import connect
from app.security import current_user, verify_password

router=APIRouter(prefix="/api/auth/mfa")
def init_mfa():
    with connect() as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS mfa(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,secret TEXT NOT NULL,enabled INTEGER DEFAULT 0,last_step INTEGER DEFAULT -1);
        CREATE TABLE IF NOT EXISTS mfa_codes(user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,digest TEXT NOT NULL,PRIMARY KEY(user_id,digest));""")
def otp(secret,step):
    raw=hmac.new(base64.b32decode(secret),struct.pack(">Q",step),hashlib.sha1).digest()
    i=raw[-1]&15
    return str((int.from_bytes(raw[i:i+4],"big")&0x7fffffff)%1000000).zfill(6)
def match(row,code):
    now=int(time.time())//30
    return next((s for s in (now-1,now,now+1) if s>row["last_step"] and hmac.compare_digest(otp(row["secret"],s),code)),None)
def digest(code): return hashlib.sha256(code.encode()).hexdigest()
def require_factor(db,uid,code):
    row=db.execute("SELECT * FROM mfa WHERE user_id=? AND enabled=1",(uid,)).fetchone()
    if not row:return
    if not code:raise HTTPException(401,"Authenticator or recovery code required")
    step=match(row,code)
    if step is not None:
        db.execute("UPDATE mfa SET last_step=? WHERE user_id=?",(step,uid))
    elif not db.execute("DELETE FROM mfa_codes WHERE user_id=? AND digest=?",(uid,digest(code))).rowcount:
        raise HTTPException(401,"Invalid or used second factor")
class Proof(BaseModel):
    password:str=Field(min_length=1,max_length=128)
    code:str=Field(default="",max_length=128)
def password_check(db,uid,password):
    row=db.execute("SELECT password_hash FROM users WHERE id=?",(uid,)).fetchone()
    if not verify_password(password,row["password_hash"]):raise HTTPException(403,"Incorrect password")
@router.post("/setup")
def setup(data:Proof,account=Depends(current_user)):
    uid=account["id"]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        password_check(db,uid,data.password)
        if db.execute("SELECT 1 FROM mfa WHERE user_id=? AND enabled=1",(uid,)).fetchone():raise HTTPException(409,"Already enabled")
        secret=base64.b32encode(secrets.token_bytes(20)).decode()
        db.execute("INSERT INTO mfa(user_id,secret) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret,last_step=-1",(uid,secret))
    return {"secret":secret}
@router.post("/enable")
def enable(data:Proof,account=Depends(current_user)):
    uid=account["id"]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        password_check(db,uid,data.password)
        row=db.execute("SELECT * FROM mfa WHERE user_id=? AND enabled=0",(uid,)).fetchone()
        step=match(row,data.code) if row else None
        if step is None:raise HTTPException(400,"Invalid setup code")
        codes=[secrets.token_hex(16) for _ in range(10)]
        db.execute("UPDATE mfa SET enabled=1,last_step=? WHERE user_id=?",(step,uid))
        db.execute("DELETE FROM mfa_codes WHERE user_id=?",(uid,))
        db.executemany("INSERT INTO mfa_codes VALUES(?,?)",[(uid,digest(c)) for c in codes])
        db.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
    return {"recovery_codes":codes}
@router.post("/disable")
def disable(data:Proof,account=Depends(current_user)):
    uid=account["id"]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        password_check(db,uid,data.password)
        require_factor(db,uid,data.code)
        db.execute("DELETE FROM mfa_codes WHERE user_id=?",(uid,))
        db.execute("DELETE FROM mfa WHERE user_id=?",(uid,))
        db.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
    return {"success":True}
