from __future__ import annotations

from app.agents.guardrails import PolicyConfig
from app.agents.llm import FakeLLM, LLMClient, OpenAIClient
from app.agents.pipeline import AgentPipeline
from app.core.config import LLMProvider, Settings


def build_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider is LLMProvider.OPENAI:
        if settings.openai_api_key is None:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return OpenAIClient(
            api_key=settings.openai_api_key.get_secret_value(),
            model=settings.openai_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    return FakeLLM()


def build_pipeline(settings: Settings, llm: LLMClient | None = None) -> AgentPipeline:
    return AgentPipeline(
        llm=llm or build_llm(settings),
        policy=PolicyConfig(
            router_min_confidence=settings.router_min_confidence,
            resolve_min_confidence=settings.resolve_min_confidence,
        ),
    )
