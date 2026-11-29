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

    # Outgoing email and SMS (FR-AUTH-004, FR-MAT-003, FR-DOC-009). "none" turns a channel off; "file" writes each
    # message to MESSAGE_FILE_DIR instead of sending it (development and demos).
    public_base_url: str = ""               # e.g. https://psms.example.com — used in password-reset links
    email_backend: str = "none"             # none | smtp | file
    email_from: str = ""                    # e.g. "Pawn Shop <no-reply@example.com>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_security: str = "starttls"         # starttls | ssl | none
    smtp_timeout_seconds: int = 20
    sms_backend: str = "none"               # none | webhook | file
    sms_webhook_url: str = ""               # receives POST {"to", "message", "sender"} as JSON
    sms_webhook_token: str = ""             # sent as "Authorization: Bearer <token>" when set
    sms_sender: str = ""
    message_file_dir: str = "./var/outbox"
    message_max_attempts: int = 5
    password_reset_minutes: int = 30        # FR-AUTH-004 AC2 proposed 30 minutes

    cors_origins: str = ""                  # comma separated; empty = same-origin only
    expose_docs: bool = True                 # NFR-SEC-013: disable in production

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
