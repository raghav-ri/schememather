"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings for the SchemeMatch backend service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "AI-Driven SchemeMatch"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000"

    database_url: str = "sqlite:///./schemematch_dev.db"

    jwt_secret_key: str = Field(
        default="dev-only-change-this-jwt-secret-key-at-least-32-chars",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    field_encryption_key: str = ""

    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None

    redis_url: str = "redis://localhost:6379/0"

    vector_store_backend: str = "pgvector"
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dimension: int = 384
    enable_bm25: bool = True

    rank_weight_eligibility: float = 0.50
    rank_weight_semantic: float = 0.30
    rank_weight_need_fit: float = 0.20

    llm_provider: str = "template_only"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    openai_compat_model: str = ""

    rate_limit_requests_per_minute: int = 120

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
