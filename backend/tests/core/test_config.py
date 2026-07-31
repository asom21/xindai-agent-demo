# pyright: reportCallIssue=false

from pydantic import SecretStr

from app.core.config import Settings


def test_settings_start_without_model_key() -> None:
    settings = Settings(_env_file=None)

    assert settings.deepseek_api_key is None
    assert settings.deepseek_model == "deepseek-v4-flash"
    assert str(settings.deepseek_base_url).rstrip("/") == "https://api.deepseek.com"


def test_settings_parse_cors_and_limits() -> None:
    settings = Settings(
        _env_file=None,
        CORS_ORIGINS='["http://localhost:5173"]',
        RUN_REQUEST_LIMIT=6,
        RUN_TOTAL_TOKEN_LIMIT=9000,
        RUN_OUTPUT_TOKEN_LIMIT=2000,
    )

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.run_request_limit == 6
    assert settings.run_total_token_limit == 9000
    assert settings.run_output_token_limit == 2000


def test_settings_hide_model_key_from_repr() -> None:
    settings = Settings(_env_file=None, DEEPSEEK_API_KEY=SecretStr("test-key"))

    assert "test-key" not in repr(settings)
