from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core.config import Environment, LLMProvider, Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.rate_limit import InMemoryTokenBucket
from app.core.security import Principal, Role, authenticate


class TestTokenBucket:
    def test_allows_burst_then_throttles(self) -> None:
        bucket = InMemoryTokenBucket(rate_per_minute=60, burst=3)
        assert [bucket.take("k", now=0.0).allowed for _ in range(4)] == [True, True, True, False]

    def test_refills_over_time(self) -> None:
        bucket = InMemoryTokenBucket(rate_per_minute=60, burst=1)
        assert bucket.take("k", now=0.0).allowed
        denied = bucket.take("k", now=0.1)
        assert not denied.allowed
        assert denied.retry_after_seconds == pytest.approx(0.9)
        assert bucket.take("k", now=1.0).allowed

    def test_keys_are_isolated(self) -> None:
        bucket = InMemoryTokenBucket(rate_per_minute=60, burst=1)
        assert bucket.take("a", now=0.0).allowed
        assert bucket.take("b", now=0.0).allowed

    def test_memory_is_bounded(self) -> None:
        bucket = InMemoryTokenBucket(rate_per_minute=60, burst=1, max_keys=10)
        for i in range(100):
            bucket.take(f"ip:{i}", now=0.0)
        assert len(bucket._buckets) <= 10


class TestSettings:
    @pytest.mark.parametrize(
        "url",
        ["postgres://u:p@h/db", "postgresql://u:p@h/db", "postgresql+psycopg2://u:p@h/db"],
    )
    def test_normalises_postgres_urls(self, url: str) -> None:
        assert Settings(database_url=url).database_url == "postgresql+psycopg://u:p@h/db"

    def test_origins_accept_comma_separated_env_value(self) -> None:
        settings = Settings(cors_allow_origins="https://a.dev, https://b.dev")  # type: ignore[arg-type]
        assert settings.cors_allow_origins == ["https://a.dev", "https://b.dev"]

    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"database_url": "sqlite://"}, "SQLite"),
            ({"api_keys": SecretStr("")}, "API_KEYS"),
            ({"llm_provider": LLMProvider.FAKE}, "fake"),
        ],
    )
    def test_production_rejects_unsafe_config(self, overrides: dict, message: str) -> None:
        base = {
            "environment": Environment.PRODUCTION,
            "database_url": "postgresql://u:p@h/db",
            "api_keys": SecretStr("k:svc:operator"),
            "llm_provider": LLMProvider.OPENAI,
            "openai_api_key": SecretStr("sk-test"),
        }
        with pytest.raises(ValueError, match=message):
            Settings(**(base | overrides)).validate_for_runtime()


class TestAuth:
    settings = Settings(api_keys=SecretStr("k1:alice:operator,k2:bob:viewer"))

    def test_resolves_principal(self) -> None:
        assert authenticate("k1", self.settings) == Principal("alice", Role.OPERATOR)

    @pytest.mark.parametrize("key", [None, "", "nope", "k1 "])
    def test_rejects_missing_or_unknown_keys(self, key: str | None) -> None:
        with pytest.raises(UnauthorizedError):
            authenticate(key, self.settings)

    def test_role_hierarchy(self) -> None:
        viewer = Principal("v", Role.VIEWER)
        supervisor = Principal("s", Role.SUPERVISOR)
        assert supervisor.has(Role.OPERATOR)
        assert not viewer.has(Role.OPERATOR)
        assert ForbiddenError.status == 403
