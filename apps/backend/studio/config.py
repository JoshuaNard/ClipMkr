from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./studio.sqlite3"
    redis_url: str = "redis://127.0.0.1:6379/0"
    media_root: Path = Path(".data")
    static_root: Path | None = None
    studio_password: SecretStr | None = None
    studio_hosts: str = "localhost,127.0.0.1,testserver"
    max_upload_mb: int = Field(2048, gt=0)
    max_storage_mb: int = Field(51200, gt=0)
    retention_days: int = Field(30, ge=0)

    @property
    def storage_limit(self) -> int:
        return self.max_storage_mb * 1024**2

    @property
    def max_upload(self) -> int:
        return self.max_upload_mb * 1024**2


settings = Settings()
