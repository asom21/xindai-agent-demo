from pydantic import (
    AnyHttpUrl,
    Field,
    NonNegativeInt,
    PositiveInt,
    SecretStr,
    TypeAdapter,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

_CORS_ORIGINS_ADAPTER = TypeAdapter(list[str])


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
        validate_by_name=True,
    )

    deepseek_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="DEEPSEEK_API_KEY",
    )
    deepseek_base_url: AnyHttpUrl = Field(
        default=AnyHttpUrl("https://api.deepseek.com"),
        validation_alias="DEEPSEEK_BASE_URL",
    )
    deepseek_model: str = Field(
        default="deepseek-v4-flash",
        validation_alias="DEEPSEEK_MODEL",
    )
    logfire_token: SecretStr | None = Field(default=None, validation_alias="LOGFIRE_TOKEN")
    logfire_trace_url_template: str | None = Field(
        default=None,
        validation_alias="LOGFIRE_TRACE_URL_TEMPLATE",
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173"],
        validation_alias="CORS_ORIGINS",
    )
    fetch_agent_retries: NonNegativeInt = Field(
        default=2,
        validation_alias="FETCH_AGENT_RETRIES",
    )
    sse_heartbeat_interval_ms: PositiveInt = Field(
        default=5_000,
        validation_alias="SSE_HEARTBEAT_INTERVAL_MS",
    )
    sse_stale_after_ms: PositiveInt = Field(
        default=20_000,
        validation_alias="SSE_STALE_AFTER_MS",
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return _CORS_ORIGINS_ADAPTER.validate_json(value)
        return value

    @field_validator("deepseek_api_key", "logfire_token", mode="before")
    @classmethod
    def normalize_blank_secret(cls, value: object) -> object:
        if isinstance(value, SecretStr):
            return value if value.get_secret_value().strip() else None
        if isinstance(value, str):
            return value if value.strip() else None
        return value
