import hashlib, secrets, time, smtplib, ssl
from email.message import EmailMessage
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from app.config import settings
from app.db import connect
from app.security import current_user, hash_password

router=APIRouter(prefix="/api/auth")
def digest(token): return hashlib.sha256(token.encode()).hexdigest()

def init_recovery():
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS verified_emails(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,email TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS recovery_tokens(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,email TEXT NOT NULL,purpose TEXT NOT NULL,expires INTEGER NOT NULL)")

def issue(uid,email,purpose):
    token=secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("DELETE FROM recovery_tokens WHERE expires<=? OR (user_id=? AND purpose=?)",(int(time.time()),uid,purpose))
        db.execute("INSERT INTO recovery_tokens VALUES(?,?,?,?,?)",(digest(token),uid,email,purpose,int(time.time())+900))
    return token

def send(email,purpose,token):
    if not settings.smtp_host or not settings.smtp_from:
        raise HTTPException(503,"Email service not configured")
    msg=EmailMessage()
    msg["From"]=settings.smtp_from
    msg["To"]=email
    msg["Subject"]="RZXXY account "+purpose
    msg.set_content("Enter this one-time token in Code Studio. Expires in 15 minutes.\n"+token)
    try:
        with smtplib.SMTP_SSL(settings.smtp_host,settings.smtp_port,context=ssl.create_default_context(),timeout=10) as smtp:
            if settings.smtp_user: smtp.login(settings.smtp_user,settings.smtp_password)
            smtp.send_message(msg)
    except (OSError,smtplib.SMTPException):
        raise HTTPException(503,"Email delivery unavailable")

class EmailInput(BaseModel):
    email:str=Field(min_length=5,max_length=254)
class TokenInput(BaseModel):
    token:str=Field(min_length=32,max_length=128)
class ResetInput(TokenInput):
    password:str=Field(min_length=12,max_length=128)

@router.post("/verify/request")
def request_verification(account=Depends(current_user)):
    send(account["email"],"verify",issue(account["id"],account["email"],"verify"))
    return {"accepted":True}

@router.post("/reset/request")
def request_reset(data:EmailInput):
    if not settings.smtp_host or not settings.smtp_from: raise HTTPException(503,"Email service not configured")
    with connect() as db:
        row=db.execute("SELECT id,email FROM users WHERE email=?",(data.email.strip().lower(),)).fetchone()
    if row:
        try: send(row["email"],"reset",issue(row["id"],row["email"],"reset"))
        except HTTPException: pass
    return {"accepted":True}

def consume(token,purpose,password=None):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT r.user_id,r.email FROM recovery_tokens r JOIN users u ON u.id=r.user_id AND u.email=r.email WHERE r.digest=? AND r.purpose=? AND r.expires>?",(digest(token),purpose,int(time.time()))).fetchone()
        if not row: raise HTTPException(400,"Invalid or expired token")
        uid=row["user_id"]
        if purpose=="verify":
            db.execute("INSERT INTO verified_emails VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET email=excluded.email",(uid,row["email"]))
        else:
            db.execute("UPDATE users SET password_hash=? WHERE id=?",(hash_password(password),uid))
            db.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
        db.execute("DELETE FROM recovery_tokens WHERE user_id=? AND purpose=?",(uid,purpose))
    return {"success":True}

@router.post("/verify/confirm")
def verify(data:TokenInput): return consume(data.token,"verify")
@router.post("/reset/confirm")
def reset(data:ResetInput): return consume(data.token,"reset",data.password)
