from pathlib import Path

from pydantic import SecretStr
from pydantic_ai.settings import ModelSettings
from pytest import MonkeyPatch, mark

from app.agents.fetch.models import ThinkingLevel
from app.core.config import Settings
from app.runtime.model import (
    create_model_runtime,
    model_settings_for_thinking,
    resolve_effective_thinking,
)


def _clear_deepseek_environment(monkeypatch: MonkeyPatch) -> None:
    for name in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_model_runtime_is_optional_without_key(monkeypatch: MonkeyPatch) -> None:
    _clear_deepseek_environment(monkeypatch)
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert create_model_runtime(settings) is None


@mark.parametrize("env_value", ["", "   "])
def test_model_runtime_is_optional_for_blank_key_from_env_file(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
    env_value: str,
) -> None:
    _clear_deepseek_environment(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(f"DEEPSEEK_API_KEY={env_value}\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)  # pyright: ignore[reportCallIssue]

    assert settings.deepseek_api_key is None
    assert create_model_runtime(settings) is None


def test_model_runtime_uses_one_configured_deepseek_model() -> None:
    runtime = create_model_runtime(
        Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            deepseek_api_key=SecretStr("test-key"),
            deepseek_base_url="https://example.invalid",
            deepseek_model="deepseek-v4-flash",
        )
    )

    assert runtime is not None
    assert runtime.model.model_name == "deepseek-v4-flash"
    assert runtime.model_name == "deepseek-v4-flash"
    assert str(runtime.client.base_url).rstrip("/") == "https://example.invalid"
    assert runtime.supports_thinking is True
    assert runtime.thinking_always_enabled is False


def test_thinking_level_maps_to_native_run_settings() -> None:
    assert model_settings_for_thinking(ThinkingLevel.OFF) == ModelSettings(thinking=False)
    assert model_settings_for_thinking(ThinkingLevel.LOW) == ModelSettings(thinking="low")
    assert model_settings_for_thinking(ThinkingLevel.MEDIUM) == ModelSettings(thinking="medium")
    assert model_settings_for_thinking(ThinkingLevel.HIGH) == ModelSettings(thinking="high")


def test_effective_thinking_reports_provider_behavior() -> None:
    assert resolve_effective_thinking(ThinkingLevel.OFF, True, True) == "provider_default"
    assert resolve_effective_thinking(ThinkingLevel.HIGH, False, False) is None
    assert resolve_effective_thinking(ThinkingLevel.LOW, True, False) == "low"
    assert resolve_effective_thinking(ThinkingLevel.OFF, True, False) == "off"


def test_model_runtime_reports_effective_thinking() -> None:
    runtime = create_model_runtime(
        Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            deepseek_api_key=SecretStr("test-key"),
        )
    )

    assert runtime is not None
    assert runtime.effective_thinking(ThinkingLevel.MEDIUM) == "medium"


async def test_model_runtime_closes_client() -> None:
    runtime = create_model_runtime(
        Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            deepseek_api_key=SecretStr("test-key"),
        )
    )

    assert runtime is not None
    await runtime.close()
    assert runtime.client.is_closed() is True
