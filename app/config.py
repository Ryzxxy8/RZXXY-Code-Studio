import secrets
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_prefix="RZXXY_",env_file=".env",extra="ignore")
    smtp_host:str=""
    smtp_port:int=465
    smtp_from:str=""
    smtp_user:str=""
    smtp_password:str=""
    worker_url:str=""
    worker_token:str=""
    production:bool=False
    redis_url:str=""
    public_origin:str=""
    @property
    def session_secret_configured(self)->bool:
        return "session_secret" in self.model_fields_set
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
