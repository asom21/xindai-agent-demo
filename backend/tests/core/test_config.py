from pathlib import Path

from pydantic import SecretStr
from pytest import MonkeyPatch, mark

from app.core.config import Settings


def _clear_deepseek_environment(monkeypatch: MonkeyPatch) -> None:
    for name in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_settings_start_without_model_key(monkeypatch: MonkeyPatch) -> None:
    _clear_deepseek_environment(monkeypatch)
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert settings.deepseek_api_key is None
    assert settings.deepseek_model == "deepseek-v4-flash"
    assert str(settings.deepseek_base_url).rstrip("/") == "https://api.deepseek.com"
    assert settings.sse_heartbeat_interval_ms == 5_000
    assert settings.sse_stale_after_ms == 20_000
    backend_root = Path(__file__).resolve().parents[2]
    assert settings.fetch_builtin_skills_path == backend_root / "skills" / "fetch"
    assert settings.fetch_active_skills_path == backend_root / "agent-skills" / "fetch"


def test_settings_parse_cors_and_phase_retry_settings(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:5173"]')
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        fetch_tool_retries=2,
        deepseek_http_max_retries=5,
    )

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.fetch_tool_retries == 2
    assert settings.deepseek_http_max_retries == 5
    assert "fetch_intent_output_retries" not in Settings.model_fields
    assert "fetch_agent_retries" not in Settings.model_fields
    assert "fetch_extraction_output_retries" not in Settings.model_fields
    assert {
        "run_request_limit",
        "run_total_token_limit",
        "run_output_token_limit",
        "fetch_message_max_chars",
    }.isdisjoint(Settings.model_fields)


def test_settings_accept_validation_aliases_in_direct_construction() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        CORS_ORIGINS='["http://localhost:5173"]',  # pyright: ignore[reportCallIssue]
        FETCH_TOOL_RETRIES=0,  # pyright: ignore[reportCallIssue]
        DEEPSEEK_HTTP_MAX_RETRIES=1,  # pyright: ignore[reportCallIssue]
        SSE_HEARTBEAT_INTERVAL_MS=1_500,  # pyright: ignore[reportCallIssue]
        SSE_STALE_AFTER_MS=9_000,  # pyright: ignore[reportCallIssue]
    )

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.fetch_tool_retries == 0
    assert settings.deepseek_http_max_retries == 1
    assert settings.sse_heartbeat_interval_ms == 1_500
    assert settings.sse_stale_after_ms == 9_000


def test_settings_resolve_relative_and_absolute_skill_directories(tmp_path: Path) -> None:
    absolute_active = tmp_path / "active-skills"
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        fetch_builtin_skills_dir="custom/builtin",
        fetch_active_skills_dir=absolute_active,
    )

    assert settings.fetch_builtin_skills_path == (
        Path(__file__).resolve().parents[2] / "custom" / "builtin"
    )
    assert settings.fetch_active_skills_path == absolute_active.resolve()


def test_settings_hide_model_key_from_repr() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("test-key"),
    )

    assert "test-key" not in repr(settings)


def test_settings_accept_snake_case_model_overrides() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("test-only"),
        deepseek_base_url="https://example.invalid",
        deepseek_model="custom-model",
    )

    assert settings.deepseek_api_key is not None
    assert settings.deepseek_api_key.get_secret_value() == "test-only"
    assert str(settings.deepseek_base_url).rstrip("/") == "https://example.invalid"
    assert settings.deepseek_model == "custom-model"


@mark.parametrize("blank_value", ["", "   ", SecretStr(""), SecretStr(" \t")])
def test_settings_normalize_blank_sensitive_values(blank_value: str | SecretStr) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=blank_value,
        logfire_token=blank_value,
    )

    assert settings.deepseek_api_key is None
    assert settings.logfire_token is None


def test_settings_preserve_non_empty_secret_contents() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("  test-only  "),
        logfire_token=SecretStr("  logfire-only  "),
    )

    assert settings.deepseek_api_key is not None
    assert settings.deepseek_api_key.get_secret_value() == "  test-only  "
    assert settings.logfire_token is not None
    assert settings.logfire_token.get_secret_value() == "  logfire-only  "
