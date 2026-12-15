from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from tree_app.infrastructure.config import (
    Settings,
    clear_settings_cache,
    get_settings,
    to_asyncpg_url,
)

EXPECTED_FIELDS = {
    "env",
    "log_level",
    "log_json",
    "api_prefix",
    "cors_origins",
    "public_base_url",
    "database_url",
    "database_pool_size",
    "database_echo",
    "redis_url",
    "outbox_poll_interval",
    "outbox_inline_relay",
    "embedding_dim",
    "s3_endpoint",
    "s3_public_endpoint",
    "s3_access_key",
    "s3_secret_key",
    "s3_bucket",
    "s3_region",
    "s3_use_ssl",
    "media_max_bytes",
    "media_allowed_types",
    "llm_provider",
    "llm_model",
    "llm_base_url",
    "llm_api_key",
    "embedding_provider",
    "embedding_model",
    "embedding_base_url",
    "embedding_api_key",
    "familysearch_base_url",
    "familysearch_api_key",
    "wikitree_base_url",
    "wikitree_api_key",
    "living_age_years",
    "redact_living_by_default",
    "share_token_ttl_days",
    "metrics_enabled",
    "otel_enabled",
    "otel_endpoint",
    "rate_limit_per_minute",
    "security_headers",
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    import os

    for key in list(os.environ):
        if key.startswith("TREE_"):
            monkeypatch.delenv(key, raising=False)
    yield


def test_settings_declares_all_env_example_fields() -> None:
    assert set(Settings.model_fields) == EXPECTED_FIELDS


def test_defaults_match_env_example(clean_env: None) -> None:
    settings = Settings(_env_file=None)

    assert settings.env == "development"
    assert settings.log_level == "INFO"
    assert settings.log_json is True
    assert settings.api_prefix == "/api/v1"
    assert settings.cors_origins == ["http://localhost:5173", "http://localhost:8080"]
    assert settings.public_base_url == "http://localhost:8080"
    assert settings.database_url == "postgresql+asyncpg://tree:tree@localhost:5432/tree"
    assert settings.database_pool_size == 10
    assert settings.database_echo is False
    assert settings.redis_url == "redis://localhost:6379/0"
    assert settings.outbox_poll_interval == 2.0
    assert settings.outbox_inline_relay is True
    assert settings.embedding_dim == 384
    assert settings.s3_endpoint == "http://localhost:9000"
    assert settings.s3_public_endpoint == "http://localhost:9000"
    assert settings.s3_access_key == "tree"
    assert settings.s3_secret_key == "tree-secret"
    assert settings.s3_bucket == "tree-media"
    assert settings.s3_region == "us-east-1"
    assert settings.s3_use_ssl is False
    assert settings.media_max_bytes == 26214400
    assert settings.media_allowed_types == [
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/gif",
        "application/pdf",
    ]
    assert settings.llm_provider == "deterministic"
    assert settings.llm_model == "deterministic-fake"
    assert settings.llm_base_url == ""
    assert settings.llm_api_key == ""
    assert settings.embedding_provider == "deterministic"
    assert settings.embedding_model == "deterministic-hash"
    assert settings.embedding_base_url == ""
    assert settings.embedding_api_key == ""
    assert settings.familysearch_base_url == "https://api.familysearch.org"
    assert settings.familysearch_api_key == ""
    assert settings.wikitree_base_url == "https://api.wikitree.com"
    assert settings.wikitree_api_key == ""
    assert settings.living_age_years == 100
    assert settings.redact_living_by_default is True
    assert settings.share_token_ttl_days == 0
    assert settings.metrics_enabled is True
    assert settings.otel_enabled is False
    assert settings.otel_endpoint == "http://localhost:4318"
    assert settings.rate_limit_per_minute == 600
    assert settings.security_headers is True


def test_env_overrides(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TREE_ENV", "production")
    monkeypatch.setenv("TREE_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("TREE_LOG_JSON", "false")
    monkeypatch.setenv("TREE_API_PREFIX", "/v2")
    monkeypatch.setenv("TREE_CORS_ORIGINS", '["https://app.example"]')
    monkeypatch.setenv("TREE_DATABASE_URL", "")
    monkeypatch.setenv("TREE_DATABASE_POOL_SIZE", "5")
    monkeypatch.setenv("TREE_DATABASE_ECHO", "true")
    monkeypatch.setenv("TREE_REDIS_URL", "")
    monkeypatch.setenv("TREE_OUTBOX_POLL_INTERVAL", "1.5")
    monkeypatch.setenv("TREE_OUTBOX_INLINE_RELAY", "false")
    monkeypatch.setenv("TREE_EMBEDDING_DIM", "768")
    monkeypatch.setenv("TREE_S3_USE_SSL", "true")
    monkeypatch.setenv("TREE_MEDIA_ALLOWED_TYPES", '["image/png"]')
    monkeypatch.setenv("TREE_LLM_PROVIDER", "openai")
    monkeypatch.setenv("TREE_LLM_API_KEY", "secret")
    monkeypatch.setenv("TREE_EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("TREE_LIVING_AGE_YEARS", "120")
    monkeypatch.setenv("TREE_REDACT_LIVING_BY_DEFAULT", "false")
    monkeypatch.setenv("TREE_SHARE_TOKEN_TTL_DAYS", "7")
    monkeypatch.setenv("TREE_SECURITY_HEADERS", "false")
    monkeypatch.setenv("TREE_UNKNOWN_SETTING", "ignored")

    settings = Settings(_env_file=None)

    assert settings.env == "production"
    assert settings.log_level == "DEBUG"
    assert settings.log_json is False
    assert settings.api_prefix == "/v2"
    assert settings.cors_origins == ["https://app.example"]
    assert settings.database_url == ""
    assert settings.database_pool_size == 5
    assert settings.database_echo is True
    assert settings.redis_url == ""
    assert settings.outbox_poll_interval == 1.5
    assert settings.outbox_inline_relay is False
    assert settings.embedding_dim == 768
    assert settings.s3_use_ssl is True
    assert settings.media_allowed_types == ["image/png"]
    assert settings.llm_provider == "openai"
    assert settings.llm_api_key == "secret"
    assert settings.embedding_provider == "ollama"
    assert settings.living_age_years == 120
    assert settings.redact_living_by_default is False
    assert settings.share_token_ttl_days == 7
    assert settings.security_headers is False


def test_get_settings_is_cached_and_clearable(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = get_settings()
    second = get_settings()
    assert first is second

    monkeypatch.setenv("TREE_LOG_LEVEL", "ERROR")
    monkeypatch.delenv("TREE_ENV", raising=False)
    clear_settings_cache()
    third = get_settings()
    assert third is not first

    # Cache means further env changes require clearing.
    monkeypatch.setenv("TREE_LOG_LEVEL", "WARNING")
    clear_settings_cache()
    fourth = get_settings()
    assert fourth.log_level == "WARNING"


def test_invalid_values_are_rejected(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TREE_ENV", "staging")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("TREE_ENV", "development")
    monkeypatch.setenv("TREE_DATABASE_POOL_SIZE", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_to_asyncpg_url() -> None:
    assert (
        to_asyncpg_url("postgresql://u:p@h:5432/db")
        == "postgresql+asyncpg://u:p@h:5432/db"
    )
    assert to_asyncpg_url("postgres://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert (
        to_asyncpg_url("postgresql+asyncpg://u:p@h/db")
        == "postgresql+asyncpg://u:p@h/db"
    )
    assert to_asyncpg_url("  ") == ""
