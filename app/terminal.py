"""Locked terminal API foundation; no process execution."""
from fastapi import APIRouter, Depends, HTTPException, WebSocket
from pydantic import BaseModel, Field
from app.security import current_user
from app.config import settings
from starlette.concurrency import run_in_threadpool
from urllib.parse import urlsplit

router=APIRouter(prefix="/api/terminal")

class PackageRequest(BaseModel):
    name:str=Field(min_length=1,max_length=100,pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    version:str=Field(min_length=1,max_length=64,pattern=r"^[0-9][a-zA-Z0-9.]*$")

@router.get("/capabilities")
def capabilities(account=Depends(current_user)):
    return {"interactive":False,"package_install":False}

def _origin_allowed(socket: WebSocket) -> bool:
    origins = socket.headers.getlist("origin")
    configured = settings.public_origin
    if len(origins) != 1 or not configured:
        return False
    try:
        parsed = urlsplit(configured)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path or parsed.query or parsed.fragment
                or parsed.port == 0):
            return False
        if settings.production and parsed.scheme != "https":
            return False
    except ValueError:
        return False
    return origins[0] == configured


@router.websocket("/ws")
async def terminal_socket(socket: WebSocket):
    # Fail closed before accepting or touching session state.
    if not _origin_allowed(socket):
        await socket.close(code=1008)
        return
    try:
        await run_in_threadpool(current_user, socket)
    except HTTPException:
        await socket.close(code=1008)
        return
    # Authenticated clients are still denied: no execution or ticket consumption.
    await socket.close(code=1008)

@router.post("/packages")
def install_package(package:PackageRequest,account=Depends(current_user)):
    raise HTTPException(503,"Package installation disabled")
