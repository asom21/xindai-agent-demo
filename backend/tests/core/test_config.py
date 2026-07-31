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


def test_settings_parse_cors_and_limits(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:5173"]')
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        run_request_limit=6,
        run_total_token_limit=9000,
        run_output_token_limit=2000,
    )

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.run_request_limit == 6
    assert settings.run_total_token_limit == 9000
    assert settings.run_output_token_limit == 2000


def test_settings_accept_validation_aliases_in_direct_construction() -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        CORS_ORIGINS='["http://localhost:5173"]',  # pyright: ignore[reportCallIssue]
        RUN_REQUEST_LIMIT=6,  # pyright: ignore[reportCallIssue]
        RUN_TOTAL_TOKEN_LIMIT=9000,  # pyright: ignore[reportCallIssue]
        RUN_OUTPUT_TOKEN_LIMIT=2000,  # pyright: ignore[reportCallIssue]
    )

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.run_request_limit == 6
    assert settings.run_total_token_limit == 9000
    assert settings.run_output_token_limit == 2000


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
