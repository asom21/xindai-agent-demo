from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.settings import ModelSettings
from pydantic_ai.settings import ThinkingLevel as NativeThinkingLevel

from app.agents.fetch.models import ThinkingLevel
from app.core.config import Settings

type EffectiveThinking = Literal["provider_default", "off", "low", "high"]

_NATIVE_THINKING_BY_LEVEL: Mapping[ThinkingLevel, NativeThinkingLevel] = {
    ThinkingLevel.OFF: False,
    ThinkingLevel.LOW: "low",
    ThinkingLevel.HIGH: "high",
}


@dataclass(slots=True)
class ModelRuntime:
    model: OpenAIChatModel
    client: AsyncOpenAI
    model_name: str
    supports_thinking: bool
    thinking_always_enabled: bool

    async def close(self) -> None:
        await self.client.close()

    def effective_thinking(self, level: ThinkingLevel) -> EffectiveThinking | None:
        return resolve_effective_thinking(
            level,
            self.supports_thinking,
            self.thinking_always_enabled,
        )


def create_model_runtime(settings: Settings) -> ModelRuntime | None:
    if settings.deepseek_api_key is None:
        return None

    client = AsyncOpenAI(
        api_key=settings.deepseek_api_key.get_secret_value(),
        base_url=str(settings.deepseek_base_url),
        max_retries=settings.deepseek_http_max_retries,
    )
    provider = DeepSeekProvider(openai_client=client)
    profile = provider.model_profile(settings.deepseek_model)

    return ModelRuntime(
        model=OpenAIChatModel(settings.deepseek_model, provider=provider),
        client=client,
        model_name=settings.deepseek_model,
        supports_thinking=bool(profile and profile.get("supports_thinking", False)),
        thinking_always_enabled=bool(
            profile and profile.get("thinking_always_enabled", False)
        ),
    )


def model_settings_for_thinking(level: ThinkingLevel) -> ModelSettings:
    return ModelSettings(thinking=_NATIVE_THINKING_BY_LEVEL[level])


def model_settings_for_intent(level: ThinkingLevel) -> ModelSettings:
    return ModelSettings(
        thinking=_NATIVE_THINKING_BY_LEVEL[level],
        extra_body={"response_format": {"type": "json_object"}},
    )


def resolve_effective_thinking(
    level: ThinkingLevel,
    supports_thinking: bool,
    thinking_always_enabled: bool,
) -> EffectiveThinking | None:
    if not supports_thinking:
        return None
    if thinking_always_enabled and level is ThinkingLevel.OFF:
        return "provider_default"
    return level.value
