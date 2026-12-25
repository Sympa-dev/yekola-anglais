import json
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    APP_NAME: str = "Ye Kola-Anglais API"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    APP_DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "CHANGE_ME_GENERATE_WITH_OPENSSL_RAND_HEX_32"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:4200",
        "http://127.0.0.1:4200",
        "https://ais-dev-trfyunfhbdstqujzaimczn-182264899080.europe-west2.run.app",
        "https://ais-pre-trfyunfhbdstqujzaimczn-182264899080.europe-west2.run.app",
    ]
    LOG_LEVEL: str = "INFO"

    # --- Supabase (Auth & PostgreSQL) ---
    SUPABASE_URL: str | None = None
    SUPABASE_JWT_JWKS_URL: str | None = None
    SUPABASE_JWT_ISSUER: str | None = None
    SUPABASE_JWT_AUDIENCE: str | None = "authenticated"
    SUPABASE_JWT_SECRET: str | None = None
    SUPABASE_JWT_LEEWAY_SECONDS: int = 30
    SUPABASE_DB_URL: str | None = None
    SUPABASE_ANON_KEY: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_STORAGE_S3_ENDPOINT: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "pdfs"

    # --- Database Pool ---
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_ECHO: bool = False

    # --- Redis ---
    REDIS_URL: str | None = None
    PDF_IMPORT_ASYNC_ENABLED: bool = False
    PDF_IMPORT_STALE_AFTER_SECONDS: int = Field(default=1800, gt=0)

    # --- SMTP Email ---
    SMTP_HOST: str | None = None
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = Field(default=15, gt=0)
    EMAIL_FROM: str = "noreply@yekola-anglais.example"

    # --- Cloudflare R2 (Phase 2) ---
    R2_ACCOUNT_ID: str | None = None
    R2_ACCESS_KEY_ID: str | None = None
    R2_SECRET_ACCESS_KEY: str | None = None
    R2_BUCKET: str = "yekola-anglais"
    R2_PUBLIC_BASE_URL: str | None = None

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @property
    def effective_db_url(self) -> str | None:
        return self.SUPABASE_DB_URL.strip() if self.SUPABASE_DB_URL else None

    @property
    def effective_jwks_url(self) -> str | None:
        if self.SUPABASE_JWT_JWKS_URL and self.SUPABASE_JWT_JWKS_URL.strip():
            return self.SUPABASE_JWT_JWKS_URL.strip()
        if self.SUPABASE_URL and self.SUPABASE_URL.strip():
            return f"{self.SUPABASE_URL.strip().rstrip('/')}/auth/v1/.well-known/jwks.json"
        return None

    @property
    def effective_jwt_issuer(self) -> str | None:
        if self.SUPABASE_JWT_ISSUER and self.SUPABASE_JWT_ISSUER.strip():
            return self.SUPABASE_JWT_ISSUER.strip()
        if self.SUPABASE_URL and self.SUPABASE_URL.strip():
            return f"{self.SUPABASE_URL.strip().rstrip('/')}/auth/v1"
        return None

    @property
    def is_supabase_auth_configured(self) -> bool:
        return bool(
            self.effective_jwks_url
            or (self.SUPABASE_JWT_SECRET and self.SUPABASE_JWT_SECRET.strip())
        )

    @property
    def is_supabase_storage_configured(self) -> bool:
        return bool(
            self.SUPABASE_URL
            and self.SUPABASE_URL.strip()
            and self.SUPABASE_SERVICE_ROLE_KEY
            and self.SUPABASE_SERVICE_ROLE_KEY.strip()
            and self.SUPABASE_STORAGE_BUCKET
        )

    @property
    def is_r2_configured(self) -> bool:
        return bool(
            self.R2_ACCOUNT_ID
            and self.R2_ACCESS_KEY_ID
            and self.R2_SECRET_ACCESS_KEY
            and self.R2_BUCKET
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

