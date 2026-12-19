import secrets
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_prefix="RZXXY_",env_file=".env",extra="ignore")
    workspace:str="./workspace"
    database_path:str="./data/rzxxy.db"
    session_secret:str=secrets.token_urlsafe(48)
    session_ttl_hours:int=24
    cookie_secure:bool=False
    allow_registration:bool=True
    enable_docker_runner:bool=False
    run_timeout_seconds:int=8
    ai_api_key:str=""
    ai_base_url:str="https://api.openai.com/v1"
    ai_model:str=""
    @property
    def workspace_path(self)->Path:
        p=Path(self.workspace).expanduser().resolve();p.mkdir(parents=True,exist_ok=True);return p
settings=Settings()
