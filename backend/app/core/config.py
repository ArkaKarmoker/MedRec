from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_name: str = "MedRec API"
    app_version: str = "2.0.0"
    frontend_url: str = "http://localhost:3001"
    backend_url: str = "http://localhost:8001"
    cors_origins: str = "http://localhost:3001,http://127.0.0.1:3001"

    # Database
    database_url: str = "postgresql+asyncpg://medrec:medrec_dev_password@localhost:5433/medrec_v2"
    database_use_pgbouncer: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Redis
    redis_url: str = "redis://localhost:6380/0"

    # Auth & Security
    jwt_secret_key: str = Field(default="dev-only-change-in-production-secret-key-min-32-chars")
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 30
    jwt_refresh_expire_days: int = 14
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    trust_proxy_headers: bool = True

    # Anti-Abuse AI Quotas & Concurrency Limits
    demo_chat_hourly_limit: int = 25
    user_chat_daily_limit: int = 120
    demo_vision_hourly_limit: int = 5
    user_vision_daily_limit: int = 30
    demo_voice_hourly_limit: int = 10
    user_voice_daily_limit: int = 50
    max_concurrent_streams: int = 2
    demo_reset_interval_hours: int = 6
    demo_max_extra_sessions: int = 5

    # LLM & Embedding API Keys
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    hf_token: str = ""
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""

    # Embedding config (BAAI/bge-m3 1024d — Cloudflare Workers AI free primary + OpenRouter fallback)
    embedding_provider: str = "cloudflare"
    embedding_model: str = "@cf/baai/bge-m3"
    embedding_dim: int = 1024

    # Google OAuth2 (disabled by default until redirect URI is registered) & Demo Login
    demo_login_enabled: bool = True
    google_oauth_enabled: bool = False
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8001/api/v1/auth/google/callback"

    # Email (Resend or Gmail SMTP fallback)
    resend_api_key: str = ""
    email_from: str = "MedRec <no-reply@medrec.local>"
    email_host_user: str = ""
    email_host_password: str = ""

    # Optional Langfuse Observability
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @property
    def effective_langfuse_url(self) -> str:
        return (self.langfuse_base_url or self.langfuse_host or "https://cloud.langfuse.com").strip()

    # Dataset
    medex_csv_path: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
