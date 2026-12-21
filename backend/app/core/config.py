from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "change-me-change-me-change-me-change-me"
DEFAULT_HR_PASSWORD = "change-me-now"
DEFAULT_LINK_SECRET = "change-me-link-secret-change-me-link-secret"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://doxa:doxa@localhost:5432/doxa"
    db_hostaddr: str = ""
    db_schema: str = ""  # tests only: isolates data in a dedicated schema

    jwt_secret: str = DEFAULT_JWT_SECRET
    access_ttl_minutes: int = 15
    refresh_ttl_days: int = 14

    first_hr_email: str = "hr@doxa.local"
    first_hr_password: str = DEFAULT_HR_PASSWORD
    seed_demo_password: str = ""

    allowed_hosts: str = "localhost,127.0.0.1"
    cors_origins: str = ""

    max_body_bytes: int = 1_000_000
    max_upload_bytes: int = 10_000_000
    max_import_bytes: int = 512 * 1024

    # "limit/window_seconds" pairs, in-process sliding window
    rate_login_ip: str = "20/60"
    rate_login_email: str = "10/900"
    rate_public_ip: str = "120/60"
    rate_internal_ip: str = "120/60"

    email_backend: Literal["smtp", "memory"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_from: str = "no-reply@doxa.local"
    smtp_timeout: float = 5.0

    business_timezone: str = "Africa/Algiers"
    # Interview working hours, in the business timezone.
    work_days: str = "sun,mon,tue,wed,thu"
    work_start: str = "08:30"
    work_end: str = "16:30"
    # Base URL of the web app, used in links sent to candidates.
    public_app_url: str = "http://localhost:3000"
    password_min_length: int = 10
    # Candidate response links (HMAC-SHA256). Valid until the earlier of TTL or interview start.
    link_signing_secret: str = DEFAULT_LINK_SECRET
    link_ttl_days: int = 14
    # Uploaded candidate documents (local disk; a volume in Docker). Never served directly.
    storage_dir: str = "storage"
    # Service key(s) for /api/internal/* (comma separated, at least 32 characters each).
    internal_api_keys: str = ""
    # Shared rate-limit store for several workers, e.g. redis://redis:6379/0. Empty = in-process.
    rate_limit_redis_url: str = ""

    @property
    def docs_enabled(self) -> bool:
        return self.app_env != "prod"

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def internal_api_keys_list(self) -> list[str]:
        return [k.strip() for k in self.internal_api_keys.split(",") if k.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _refuse_default_secrets_in_prod(self) -> "Settings":
        if self.app_env == "prod":
            problems = []
            if self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32:
                problems.append("JWT_SECRET is default or shorter than 32 characters")
            if (
                self.link_signing_secret == DEFAULT_LINK_SECRET
                or len(self.link_signing_secret) < 32
            ):
                problems.append("LINK_SIGNING_SECRET is default or shorter than 32 characters")
            if any(len(k) < 32 for k in self.internal_api_keys_list):
                problems.append("INTERNAL_API_KEYS has a key shorter than 32 characters")
            if self.first_hr_password == DEFAULT_HR_PASSWORD:
                problems.append("FIRST_HR_PASSWORD is the default")
            if problems:
                raise ValueError("Refusing to start in prod: " + "; ".join(problems))
        return self


def parse_rate(value: str) -> tuple[int, int]:
    limit, window = value.split("/")
    return int(limit), int(window)


@lru_cache
def get_settings() -> Settings:
    return Settings()
