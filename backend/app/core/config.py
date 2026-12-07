"""Application settings.

All runtime configuration is read from the environment (12-factor). Settings are
validated once at startup so a misconfigured deployment fails fast instead of
failing on the first request that touches the missing value.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_ROLES = frozenset({"viewer", "operator", "supervisor"})


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LLMProvider(StrEnum):
    OPENAI = "openai"
    # Deterministic, offline provider. Used by the test suite, the eval harness
    # baseline and local development without an API key.
    FAKE = "fake"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "multi-agent-operations"
    environment: Environment = Environment.LOCAL
    log_level: str = "INFO"
    log_json: bool = True

    # --- Database -----------------------------------------------------------
    database_url: str = "sqlite:///./local.db"
    # Sized to the server's sync threadpool (40): a smaller pool turns load
    # spikes into pool-timeout 500s instead of queueing.
    db_pool_size: int = 10
    db_max_overflow: int = 30
    db_pool_timeout_seconds: int = 10
    db_statement_timeout_ms: int = 15_000

    # --- HTTP ---------------------------------------------------------------
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    cors_allow_origin_regex: str | None = None

    # Comma separated "key:principal:role" triples, e.g.
    #   API_KEYS="k1:ops-console:operator,k2:alice:supervisor"
    api_keys: SecretStr = SecretStr("")
    auth_enabled: bool = True

    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 30

    # --- LLM ----------------------------------------------------------------
    llm_provider: LLMProvider = LLMProvider.FAKE
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 20.0
    llm_max_retries: int = 2
    # USD per 1M tokens, used for per-run cost accounting.
    llm_input_cost_per_mtok: float = 0.15
    llm_output_cost_per_mtok: float = 0.60

    # --- Agent policy -------------------------------------------------------
    router_min_confidence: float = 0.6
    resolve_min_confidence: float = 0.75

    # --- Run execution ------------------------------------------------------
    # When true the API process also runs a worker thread. Convenient for
    # single-instance deployments; in production run `python -m app.worker`
    # as a separate process and set this to false.
    worker_embedded: bool = False
    worker_poll_interval_seconds: float = 1.0
    run_max_attempts: int = 3
    # Must exceed the worst-case pipeline duration (validated below), or a
    # healthy but slow run is reclaimed by a second worker mid-flight.
    run_lease_seconds: int = 300
    run_retry_base_seconds: float = 2.0

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _normalise_database_url(cls, value: str) -> str:
        # Managed Postgres providers (Neon, Render, Heroku) hand out
        # postgres:// URLs. SQLAlchemy needs the driver spelled out.
        for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @field_validator("api_keys")
    @classmethod
    def _validate_api_keys(cls, value: SecretStr) -> SecretStr:
        # Parsed here so a malformed entry fails at startup, not as a 500 on
        # every authenticated request.
        for entry in filter(None, (part.strip() for part in value.get_secret_value().split(","))):
            parts = entry.split(":")
            if len(parts) != 3 or not all(parts):
                raise ValueError("API_KEYS entries must be 'key:principal:role'")
            if parts[2] not in _ROLES:
                raise ValueError(f"API_KEYS role must be one of {sorted(_ROLES)}")
        return value

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def worst_case_pipeline_seconds(self) -> float:
        llm_calls_per_run = 2
        return llm_calls_per_run * self.llm_timeout_seconds * (self.llm_max_retries + 1)

    def validate_for_runtime(self) -> None:
        """Reject configurations that are only acceptable in local/test."""
        if self.environment in (Environment.STAGING, Environment.PRODUCTION):
            if self.is_sqlite:
                raise ValueError("SQLite is not supported outside local/test")
            if not self.auth_enabled:
                raise ValueError("AUTH_ENABLED=false is not allowed outside local/test")
            if not self.api_keys.get_secret_value():
                raise ValueError("API_KEYS must be set")
            if self.llm_provider is LLMProvider.FAKE:
                raise ValueError("LLM_PROVIDER=fake is not allowed outside local/test")
        if self.llm_provider is LLMProvider.OPENAI and self.openai_api_key is None:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        if self.run_lease_seconds <= self.worst_case_pipeline_seconds + 30:
            raise ValueError(
                f"RUN_LEASE_SECONDS ({self.run_lease_seconds}) must exceed the worst-case "
                f"pipeline time ({self.worst_case_pipeline_seconds:.0f}s) plus 30s margin"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
