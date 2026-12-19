from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='RZXXY_', env_file='.env', extra='ignore')
    workspace: str = './workspace'
    enable_docker_runner: bool = False
    run_timeout_seconds: int = 8
    @property
    def workspace_path(self) -> Path:
        p = Path(self.workspace).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

settings = Settings()
