from pydantic import BaseModel, Field
class FileWrite(BaseModel):
    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=200000)
class RunRequest(BaseModel):
    code: str = Field(min_length=1, max_length=50000)
