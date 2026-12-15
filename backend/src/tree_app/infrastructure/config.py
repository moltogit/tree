"""12-factor configuration loaded from environment variables with the TREE_ prefix."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
AIProvider = Literal["deterministic", "ollama", "openai", "gemini"]

_DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://localhost:8080"]
_DEFAULT_MEDIA_TYPES = [
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "application/pdf",
]


class Settings(BaseSettings):
    """Typed application settings. All fields map to TREE_<NAME> env vars."""

    model_config = SettingsConfigDict(
        env_prefix="TREE_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Runtime
    env: Environment = "development"
    log_level: LogLevel = "INFO"
    log_json: bool = True
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: list(_DEFAULT_CORS_ORIGINS))
    public_base_url: str = "http://localhost:8080"

    # Database
    database_url: str = "postgresql+asyncpg://tree:tree@localhost:5432/tree"
    database_pool_size: int = Field(default=10, ge=1)
    database_echo: bool = False

    # Redis / workers
    redis_url: str = "redis://localhost:6379/0"
    outbox_poll_interval: float = Field(default=2.0, gt=0)
    outbox_inline_relay: bool = True
    embedding_dim: int = Field(default=384, ge=1)

    # Object storage (MinIO / S3)
    s3_endpoint: str = "http://localhost:9000"
    s3_public_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "tree"
    s3_secret_key: str = "tree-secret"
    s3_bucket: str = "tree-media"
    s3_region: str = "us-east-1"
    s3_use_ssl: bool = False
    media_max_bytes: int = Field(default=26214400, ge=1)
    media_allowed_types: list[str] = Field(default_factory=lambda: list(_DEFAULT_MEDIA_TYPES))

    # AI providers
    llm_provider: AIProvider = "deterministic"
    llm_model: str = "deterministic-fake"
    llm_base_url: str = ""
    llm_api_key: str = ""
    embedding_provider: AIProvider = "deterministic"
    embedding_model: str = "deterministic-hash"
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    # External genealogy connectors (disabled unless an API key is configured)
    familysearch_base_url: str = "https://api.familysearch.org"
    familysearch_api_key: str = ""
    wikitree_base_url: str = "https://api.wikitree.com"
    wikitree_api_key: str = ""

    # Privacy / sharing
    living_age_years: int = Field(default=100, ge=0)
    redact_living_by_default: bool = True
    share_token_ttl_days: int = Field(default=0, ge=0)

    # Observability / hardening
    metrics_enabled: bool = True
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:4318"
    # <= 0 disables rate limiting entirely.
    rate_limit_per_minute: int = 600
    security_headers: bool = True


def to_asyncpg_url(url: str) -> str:
    """Normalize a PostgreSQL DSN so SQLAlchemy always uses the asyncpg driver."""
    normalized = url.strip()
    if normalized.startswith("postgresql://"):
        return "postgresql+asyncpg://" + normalized.removeprefix("postgresql://")
    if normalized.startswith("postgres://"):
        return "postgresql+asyncpg://" + normalized.removeprefix("postgres://")
    return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings; clear the cache in tests when env changes."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear the cached settings instance."""
    get_settings.cache_clear()
