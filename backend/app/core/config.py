"""Environment-based configuration. Secrets are injected via environment variables only."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = Field(default="development", description="development | test | production")
    database_url: str = "postgresql+psycopg://psms:psms@localhost:5432/psms"

    # Secrets: required in production (validated in main.startup)
    secret_key: str = Field(default="", description="HMAC key for keyed hashes and tokens")
    id_encryption_key: str = Field(default="", description="Fernet key for identification numbers")

    initial_admin_username: str = "sysadmin"
    initial_admin_password: str = ""

    secure_cookies: bool = False
    session_idle_minutes: int = 15          # FR-AUTH-007 proposed
    session_absolute_hours: int = 10        # FR-AUTH-007 proposed
    login_max_failures: int = 5             # FR-AUTH-008 proposed
    login_lockout_minutes: int = 15         # FR-AUTH-008 proposed
    login_rate_per_minute: int = 10         # NFR-SEC-009 proposed
    api_rate_per_minute: int = 300          # NFR-SEC-009: per session (or IP when signed out); 0 disables
    password_min_length: int = 12           # FR-AUTH-009 proposed

    file_storage_path: str = "./var/files"
    max_upload_bytes: int = 10 * 1024 * 1024  # FR-CUS-009 proposed 10 MB

    cors_origins: str = ""                  # comma separated; empty = same-origin only
    expose_docs: bool = True                 # NFR-SEC-013: disable in production

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
