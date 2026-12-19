from contextlib import asynccontextmanager
import ast, re
from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.db import init_db, connect
from app.schemas import RegisterRequest, LoginRequest, ProjectCreate, ProjectFileWrite, AIChatRequest, RunRequest
from app.security import hash_password, verify_password, issue_session, current_user
from app import project_service, ai_service
from app.services.runner import run_python, RunnerUnavailable

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app=FastAPI(title="RZXXY Code Studio Pro",version="0.3.0",lifespan=lifespan)
static=__import__("pathlib").Path(__file__).parent/"static"
app.mount("/static",StaticFiles(directory=static),name="static")

def user(request:Request): return current_user(request)

@app.get("/")
def home(): return FileResponse(static/"index.html")

@app.get("/api/health")
def health(): return {"status":"ok","service":"RZXXY Code Studio Pro","version":"0.3.0"}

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
    with connect() as db: row=db.execute("SELECT id,email,password_hash FROM users WHERE email=?",(data.email.strip().lower(),)).fetchone()
    if row is None or not verify_password(data.password,row["password_hash"]): raise HTTPException(401,"Invalid email or password")
    response.set_cookie("rzxxy_session",issue_session(row["id"]),httponly=True,secure=settings.cookie_secure,samesite="strict",max_age=settings.session_ttl_hours*3600,path="/")
    return {"user":{"id":row["id"],"email":row["email"]}}

@app.post("/api/auth/logout")
def logout(response:Response):
    response.delete_cookie("rzxxy_session",path="/",httponly=True,secure=settings.cookie_secure,samesite="strict")
    return {"logged_out":True}

@app.get("/api/me")
def me(account:dict=Depends(user)): return {"user":account}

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
    try:return run_python(data.code)
    except RunnerUnavailable as exc:raise HTTPException(503,str(exc))

@app.post("/api/ai/chat")
async def ai_chat(data:AIChatRequest,account:dict=Depends(user)):
    return await ai_service.chat(data.message,data.history)
