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
    payload=base64.urlsafe_b64encode(json.dumps({"sub":user_id,"exp":int(time.time())+settings.session_ttl_hours*3600},separators=(",",":")).encode()).decode().rstrip("=")
    sig=hmac.new(settings.session_secret.encode(),payload.encode(),hashlib.sha256).digest()
    return payload+"."+base64.urlsafe_b64encode(sig).decode().rstrip("=")
def current_user(request:Request)->dict:
    token=request.cookies.get("rzxxy_session")
    if not token or "." not in token:raise HTTPException(401,"Please sign in")
    payload,sig=token.rsplit(".",1)
    expected=base64.urlsafe_b64encode(hmac.new(settings.session_secret.encode(),payload.encode(),hashlib.sha256).digest()).decode().rstrip("=")
    if not hmac.compare_digest(sig,expected):raise HTTPException(401,"Invalid session")
    try:
        data=json.loads(base64.urlsafe_b64decode(payload+"="*(-len(payload)%4)))
        if data["exp"]<int(time.time()):raise ValueError()
        with connect() as db:row=db.execute("SELECT id,email FROM users WHERE id=?",(int(data["sub"]),)).fetchone()
        if row is None:raise ValueError()
        return dict(row)
    except Exception:raise HTTPException(401,"Session expired. Please sign in")
