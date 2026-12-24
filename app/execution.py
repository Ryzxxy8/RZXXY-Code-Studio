import httpx
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.config import settings
from app.security import current_user
from app.limits import consume

router=APIRouter(prefix="/api/execution")
class Job(BaseModel):
    code:str=Field(min_length=1,max_length=50000)
    stdin:str=Field(default="",max_length=8000)
    profile:str=Field(default="standard",pattern="^(standard|math)$")

def worker_configured():
    if not settings.worker_url or len(settings.worker_token)<32:
        return False
    try:
        url=urlsplit(settings.worker_url)
        return bool(url.hostname and url.scheme in ("http","https")
                    and (not settings.production or url.scheme=="https")
                    and not url.username and not url.password
                    and not url.query and not url.fragment)
    except ValueError:
        return False

@router.get("/profiles")
def profiles(account=Depends(current_user)):
    return {"profiles":["standard","math"],"enabled":not settings.production and worker_configured()}

@router.post("/run")
def execute(job:Job,account=Depends(current_user)):
    if settings.production:
        raise HTTPException(503,"Production execution requires a verified microVM backend")
    if not consume("execution:user:"+str(account["id"]),10):
        raise HTTPException(429,"Execution quota exceeded")
    if not worker_configured():
        raise HTTPException(503,"Dedicated worker not configured")
    try:
        with httpx.Client(timeout=45,follow_redirects=False,trust_env=False) as client:
            r=client.post(settings.worker_url.rstrip("/")+"/run",json=job.model_dump(),headers={"Authorization":"Bearer "+settings.worker_token})
            r.raise_for_status()
            return r.json()
    except (httpx.HTTPError,ValueError):
        raise HTTPException(503,"Execution worker unavailable")
