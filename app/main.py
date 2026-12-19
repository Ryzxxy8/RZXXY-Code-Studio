import ast
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.schemas import FileWrite, RunRequest
from app.services import workspace
from app.services.runner import run_python, RunnerUnavailable

app = FastAPI(title="RZXXY Code Studio Pro", version="0.2.0")
static = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static), name="static")

@app.get("/")
def home():
    return FileResponse(static / "index.html")

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "RZXXY Code Studio Pro", "version": "0.2.0"}

@app.get("/api/files")
def files():
    return {"files": workspace.list_files()}

@app.get("/api/files/content")
def read_file(path: str):
    try:
        return {"path": path, "content": workspace.read_file(path)}
    except FileNotFoundError:
        raise HTTPException(404, "File not found")
    except workspace.WorkspaceError as exc:
        raise HTTPException(400, str(exc))

@app.put("/api/files")
def save_file(data: FileWrite):
    try:
        workspace.write_file(data.path, data.content)
        return {"saved": True, "path": data.path}
    except workspace.WorkspaceError as exc:
        raise HTTPException(400, str(exc))

@app.post("/api/check")
def check_code(data: RunRequest):
    try:
        ast.parse(data.code)
        return {"valid": True, "errors": []}
    except SyntaxError as exc:
        return {"valid": False, "errors": [{"message": exc.msg, "line": exc.lineno or 1, "column": exc.offset or 1}]}

@app.post("/api/run")
def run_code(data: RunRequest):
    try:
        return run_python(data.code)
    except RunnerUnavailable as exc:
        raise HTTPException(503, str(exc))
