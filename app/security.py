import base64,hashlib,hmac,json,secrets,time
from fastapi import HTTPException,Request
from app.config import settings
from app.db import connect

def hash_password(password:str)->str:
    salt=secrets.token_bytes(16);digest=hashlib.pbkdf2_hmac("sha256",password.encode(),salt,310000)
    return base64.urlsafe_b64encode(salt+digest).decode()
def verify_password(password:str,stored:str)->bool:
    try:
        raw=base64.urlsafe_b64decode(stored.encode());actual=hashlib.pbkdf2_hmac("sha256",password.encode(),raw[:16],310000)
        return hmac.compare_digest(actual,raw[16:])
    except Exception:return False
def issue_session(user_id:int)->str:
    token=secrets.token_urlsafe(48)
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE expires<=?",(int(time.time()),))
        db.execute("INSERT INTO sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),user_id,int(time.time())+settings.session_ttl_hours*3600))
    return token

def revoke_session(token:str):
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?",(hashlib.sha256(token.encode()).hexdigest(),))

def revoke_user_sessions(user_id:int):
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE user_id=?",(user_id,))

def current_user(request:Request)->dict:
    token=request.cookies.get("rzxxy_session","")
    with connect() as db:
        row=db.execute("SELECT users.id,users.email FROM sessions JOIN users ON users.id=sessions.user_id WHERE token_hash=? AND expires>?",(hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
    if row is None: raise HTTPException(401,"Please sign in")
    return dict(row)
