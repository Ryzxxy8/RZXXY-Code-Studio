from contextlib import asynccontextmanager
import ast, re, hmac, secrets
from fastapi.responses import JSONResponse
from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.db import init_db, connect
from app.schemas import AccountUpdate, RegisterRequest, LoginRequest, ProjectCreate, ProjectFileWrite, AIChatRequest, RunRequest
from app.security import hash_password, verify_password, issue_session, current_user
from app import project_service, ai_service

@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.production and (not settings.cookie_secure or not settings.public_origin or len(settings.session_secret)<32 or not settings.session_secret_configured):
        raise RuntimeError('Production requires HTTPS origin, secure cookies and configured session secret')
    if settings.production and not settings.redis_url:
        raise RuntimeError('Production requires distributed quotas')
    init_db()
    from app.recovery import init_recovery
    init_recovery()
    from app.mfa import init_mfa
    init_mfa()
    from app.terminal_sessions import init_terminal_sessions
    init_terminal_sessions()
    yield

app=FastAPI(title="RZXXY Code Studio Pro",version="0.4.0",lifespan=lifespan)
static=__import__("pathlib").Path(__file__).parent/"static"
from app.recovery import router as recovery_router
app.include_router(recovery_router)
from app.mfa import router as mfa_router, require_factor
app.include_router(mfa_router)
from app.execution import router as execution_router
app.include_router(execution_router)
from app.terminal import router as terminal_router
app.include_router(terminal_router)
app.mount("/static",StaticFiles(directory=static),name="static")

@app.middleware("http")
async def protect(request:Request, call_next):
    if request.method not in ("GET","HEAD","OPTIONS"):
        origin=request.headers.get("origin")
        expected=settings.public_origin or str(request.base_url).rstrip("/")
        if origin and origin != expected:
            return JSONResponse({"detail":"Origin rejected"},403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail":"Cross-site request rejected"},403)
        if request.cookies.get("rzxxy_session") or settings.production:
            token=request.cookies.get("rzxxy_csrf","")
            supplied=request.headers.get("x-csrf-token","")
            if not token or not hmac.compare_digest(token,supplied):
                return JSONResponse({"detail":"CSRF token required"},403)
    from app.limits import consume, audit
    path=request.url.path
    limits={"/api/execution/run":10,"/api/auth/mfa/setup":5,"/api/auth/mfa/enable":5,"/api/auth/mfa/disable":5,"/api/auth/verify/request":3,"/api/auth/verify/confirm":10,"/api/auth/reset/request":3,"/api/auth/reset/confirm":10,"/api/auth/login":10,"/api/auth/register":5,"/api/run":10,"/api/ai/chat":20,"/api/me":10}
    limited=request.method not in ("GET","HEAD","OPTIONS") and path in limits
    if limited:
        peer=request.client.host if request.client else "unknown"
        from starlette.concurrency import run_in_threadpool
        try:
            allowed=await run_in_threadpool(consume,path+":"+peer,limits[path])
        except HTTPException as exc:
            return JSONResponse({"detail":exc.detail},exc.status_code)
        if not allowed:
            audit(path,429)
            return JSONResponse({"detail":"Rate limit exceeded"},429,headers={"Retry-After":"60"})
    response=await call_next(request)
    if limited and path.startswith("/api/auth/"):
        audit(path,response.status_code)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    return response

@app.get("/api/csrf")
def csrf(response:Response):
    token=secrets.token_urlsafe(32)
    response.set_cookie("rzxxy_csrf",token,secure=settings.cookie_secure,samesite="strict",path="/")
    return {"token":token}

def user(request:Request): return current_user(request)

@app.get("/")
def home(): return FileResponse(static/"index.html")

@app.get("/api/health")
def health(): return {"status":"ok","service":"RZXXY Code Studio Pro","version":"0.4.0"}

@app.post("/api/auth/register",status_code=201)
def register(data:RegisterRequest,response:Response):
    if not settings.allow_registration: raise HTTPException(403,"Registration is closed")
    email=data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise HTTPException(422,"Enter a valid email address")
    if len(data.password)<12: raise HTTPException(422,"Password must contain at least 12 characters")
    try:
        with connect() as db:
            cur=db.execute("INSERT INTO users(email,password_hash) VALUES(?,?)",(email,hash_password(data.password)))
            uid=cur.lastrowid
    except Exception as exc:
        if "UNIQUE" in str(exc): raise HTTPException(409,"An account with this email already exists")
        raise
    response.set_cookie("rzxxy_session",issue_session(uid),httponly=True,secure=settings.cookie_secure,samesite="strict",max_age=settings.session_ttl_hours*3600,path="/")
    return {"user":{"id":uid,"email":email}}

@app.post("/api/auth/login")
def login(data:LoginRequest,response:Response):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT id,email,password_hash FROM users WHERE email=?",(data.email.strip().lower(),)).fetchone()
        if row is None or not verify_password(data.password,row["password_hash"]): raise HTTPException(401,"Invalid email or password")
        require_factor(db,row["id"],data.code)
    response.set_cookie("rzxxy_session",issue_session(row["id"]),httponly=True,secure=settings.cookie_secure,samesite="strict",max_age=settings.session_ttl_hours*3600,path="/")
    return {"user":{"id":row["id"],"email":row["email"]}}

@app.post("/api/auth/logout")
def logout(response:Response,request:Request):
    from app.security import revoke_session
    revoke_session(request.cookies.get("rzxxy_session",""))
    response.delete_cookie("rzxxy_session",path="/",httponly=True,secure=settings.cookie_secure,samesite="strict")
    return {"logged_out":True}

@app.get("/api/me")
def me(account:dict=Depends(user)):
    with connect() as db:
        verified=db.execute("SELECT 1 FROM verified_emails WHERE user_id=? AND email=?",(account["id"],account["email"])).fetchone()
        enabled=db.execute("SELECT 1 FROM mfa WHERE user_id=? AND enabled=1",(account["id"],)).fetchone()
    return {"user":{**account,"email_verified":bool(verified),"mfa_enabled":bool(enabled)}}

@app.get("/api/projects")
def projects(account:dict=Depends(user)): return {"projects":project_service.list_projects(account["id"])}

@app.post("/api/projects",status_code=201)
def create_project(data:ProjectCreate,account:dict=Depends(user)):
    return project_service.create_project(account["id"],data.name,data.description)

@app.delete("/api/projects/{project_id}")
def delete_project(project_id:int,account:dict=Depends(user)):
    project_service.delete_project(account["id"],project_id);return {"deleted":True}

@app.get("/api/projects/{project_id}/files")
def project_files(project_id:int,account:dict=Depends(user)):
    return {"files":project_service.list_files(account["id"],project_id)}

@app.get("/api/projects/{project_id}/file")
def get_project_file(project_id:int,path:str,account:dict=Depends(user)):
    return {"path":path,"content":project_service.read_file(account["id"],project_id,path)}

@app.put("/api/projects/{project_id}/file")
def put_project_file(project_id:int,data:ProjectFileWrite,account:dict=Depends(user)):
    return project_service.write_file(account["id"],project_id,data.path,data.content)

@app.post("/api/check")
def check_code(data:RunRequest,account:dict=Depends(user)):
    try: ast.parse(data.code);return {"valid":True,"errors":[]}
    except SyntaxError as exc:return {"valid":False,"errors":[{"message":exc.msg,"line":exc.lineno or 1,"column":exc.offset or 1}]}

@app.post("/api/run")
def run_code(data:RunRequest,account:dict=Depends(user)):
    raise HTTPException(503,"Public execution disabled")

@app.post("/api/ai/chat")
async def ai_chat(data:AIChatRequest,account:dict=Depends(user)):
    return await ai_service.chat(data.message,data.history)

@app.patch("/api/me")
def update_account(data:AccountUpdate,request:Request,response:Response,account:dict=Depends(user)):
    from app.security import revoke_user_sessions
    email=data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise HTTPException(422,"Invalid email")
    import sqlite3
    try:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT password_hash FROM users WHERE id=?",(account["id"],)).fetchone()
            if not verify_password(data.current_password,row["password_hash"]):
                raise HTTPException(403,"Incorrect password")
            require_factor(db,account["id"],data.code)
            db.execute("UPDATE users SET email=?,password_hash=? WHERE id=?",(email,hash_password(data.new_password) if data.new_password else row["password_hash"],account["id"]))
            db.execute("DELETE FROM sessions WHERE user_id=?",(account["id"],))
            db.execute("DELETE FROM recovery_tokens WHERE user_id=?",(account["id"],))
            db.execute("DELETE FROM verified_emails WHERE user_id=? AND email<>?",(account["id"],email))
    except sqlite3.IntegrityError:
        raise HTTPException(409,"Email already in use")
    response.delete_cookie("rzxxy_session",path="/")
    return {"reauthenticate":True}
