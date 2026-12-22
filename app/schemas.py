from pydantic import BaseModel,Field
class FileWrite(BaseModel):
    path:str=Field(min_length=1,max_length=240)
    content:str=Field(max_length=200000)
class RunRequest(BaseModel):
    code:str=Field(min_length=1,max_length=50000)
class RegisterRequest(BaseModel):
    email:str=Field(min_length=5,max_length=254)
    password:str=Field(min_length=12,max_length=128)
class LoginRequest(BaseModel):
    code:str=Field(default='',max_length=128)
    email:str=Field(min_length=5,max_length=254)
    password:str=Field(min_length=1,max_length=128)
class ProjectCreate(BaseModel):
    name:str=Field(min_length=1,max_length=80)
    description:str=Field(default="",max_length=500)
class ProjectFileWrite(BaseModel):
    path:str=Field(min_length=1,max_length=240)
    content:str=Field(max_length=200000)
class AIChatRequest(BaseModel):
    message:str=Field(min_length=1,max_length=6000)
    history:list[dict]=Field(default_factory=list,max_length=12)

class AccountUpdate(BaseModel):
    code:str=Field(default='',max_length=128)
    email:str=Field(min_length=5,max_length=254)
    current_password:str=Field(min_length=1,max_length=128)
    new_password:str|None=Field(default=None,min_length=12,max_length=128)
