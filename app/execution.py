from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.config import settings
from app.security import current_user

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
    return {"profiles":["standard","math"],"enabled":False}

@router.post("/run")
def execute(job:Job,account=Depends(current_user)):
    # No public execution until explicit release security approval and code review.
    raise HTTPException(503,"Public execution disabled")
