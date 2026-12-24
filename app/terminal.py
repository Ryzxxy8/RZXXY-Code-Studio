"""Locked terminal API foundation; no process execution."""
from fastapi import APIRouter, Depends, HTTPException, WebSocket
from pydantic import BaseModel, Field
from app.security import current_user

router=APIRouter(prefix="/api/terminal")

class PackageRequest(BaseModel):
    name:str=Field(min_length=1,max_length=100,pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    version:str=Field(min_length=1,max_length=64,pattern=r"^[0-9][a-zA-Z0-9.]*$")

@router.get("/capabilities")
def capabilities(account=Depends(current_user)):
    return {"interactive":False,"package_install":False}

@router.websocket("/ws")
async def terminal_socket(socket:WebSocket):
    await socket.close(code=1008)

@router.post("/packages")
def install_package(package:PackageRequest,account=Depends(current_user)):
    raise HTTPException(503,"Package installation disabled")
