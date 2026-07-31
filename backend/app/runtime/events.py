import json
import re
from datetime import UTC, datetime
from typing import Final, Literal, Self, cast
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    JsonValue,
    field_validator,
)
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import IntentResult, ThinkingLevel, ValidationSummary
from app.runtime.model import EffectiveThinking

RunEventType = Literal[
    "run.started",
    "stage.started",
    "intent.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "validation.completed",
    "stage.completed",
    "run.completed",
    "run.failed",
]

PUBLIC_EVENT_TYPES: tuple[RunEventType, ...] = (
    "run.started",
    "stage.started",
    "intent.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "validation.completed",
    "stage.completed",
    "run.completed",
    "run.failed",
)

RunStatus = Literal["pending", "running", "completed", "failed", "cancelled"]
RunStageName = Literal["run", "intent", "router", "extraction", "validation"]
RunEventStatus = Literal[
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "skipped",
]
StageName = Literal["intent", "extraction"]
StageStatus = Literal["pending", "running", "completed", "failed", "cancelled"]

_ACRONYM_BOUNDARY: Final[re.Pattern[str]] = re.compile(r"([A-Z]+)([A-Z][a-z])")
_CAMEL_BOUNDARY: Final[re.Pattern[str]] = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALPHANUMERIC: Final[re.Pattern[str]] = re.compile(r"[^A-Za-z0-9]+")
_PRIVATE_SINGLE_TOKENS: Final[frozenset[str]] = frozenset({"prompt", "reasoning"})
_PRIVATE_TOKEN_SEQUENCES: Final[tuple[tuple[str, ...], ...]] = (
    ("api", "key"),
    ("document", "payload"),
    ("chain", "of", "thought"),
    ("chain", "thought"),
    ("raw", "model", "output"),
)
_PRIVATE_CONTENT_OWNERS: Final[frozenset[str]] = frozenset(
    {"reasoning", "skill", "thinking"}
)
_PRIVATE_CONTENT_TOKENS: Final[frozenset[str]] = frozenset(
    {"body", "content", "instruction", "instructions", "text"}
)
_PRIVATE_COMPACT_SEQUENCES: Final[frozenset[str]] = frozenset(
    "".join(sequence) for sequence in _PRIVATE_TOKEN_SEQUENCES
)
_PRIVATE_COMPACT_CONTENT_PAIRS: Final[frozenset[str]] = frozenset(
    owner + content
    for owner in _PRIVATE_CONTENT_OWNERS
    for content in _PRIVATE_CONTENT_TOKENS
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _event_key_tokens(key: str) -> tuple[str, ...]:
    separated = _ACRONYM_BOUNDARY.sub(r"\1 \2", key)
    separated = _CAMEL_BOUNDARY.sub(r"\1 \2", separated)
    return tuple(
        token.casefold()
        for token in _NON_ALPHANUMERIC.split(separated)
        if token
    )


def _contains_token_sequence(
    tokens: tuple[str, ...],
    sequence: tuple[str, ...],
) -> bool:
    width = len(sequence)
    return any(
        tokens[index : index + width] == sequence
        for index in range(len(tokens) - width + 1)
    )


def _is_private_event_key(key: str) -> bool:
    tokens = _event_key_tokens(key)
    token_set = frozenset(tokens)
    compact = "".join(tokens)
    return (
        bool(token_set & _PRIVATE_SINGLE_TOKENS)
        or any(
            _contains_token_sequence(tokens, sequence)
            for sequence in _PRIVATE_TOKEN_SEQUENCES
        )
        or (
            bool(token_set & _PRIVATE_CONTENT_OWNERS)
            and bool(token_set & _PRIVATE_CONTENT_TOKENS)
        )
        or any(
            compact.endswith(sequence)
            for sequence in _PRIVATE_COMPACT_SEQUENCES
        )
        or any(
            compact == token or compact.endswith(token)
            for token in _PRIVATE_SINGLE_TOKENS
        )
        or any(pair in compact for pair in _PRIVATE_COMPACT_CONTENT_PAIRS)
    )


def _reject_private_event_data(value: object) -> None:
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        for key, nested_value in mapping.items():
            if isinstance(key, str) and _is_private_event_key(key):
                raise ValueError(f"private field is not allowed in event data: {key}")
            _reject_private_event_data(nested_value)
    elif isinstance(value, list):
        for nested_value in cast(list[object], value):
            _reject_private_event_data(nested_value)


class UsageSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)

    @classmethod
    def from_usage(cls, usage: RunUsage) -> Self:
        return cls(
            requests=usage.requests,
            tool_calls=usage.tool_calls,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            total_tokens=usage.total_tokens,
        )

    def delta_from(self, previous: Self) -> Self:
        return type(self)(
            requests=max(self.requests - previous.requests, 0),
            tool_calls=max(self.tool_calls - previous.tool_calls, 0),
            input_tokens=max(self.input_tokens - previous.input_tokens, 0),
            output_tokens=max(self.output_tokens - previous.output_tokens, 0),
            cache_read_tokens=max(
                self.cache_read_tokens - previous.cache_read_tokens,
                0,
            ),
            cache_write_tokens=max(
                self.cache_write_tokens - previous.cache_write_tokens,
                0,
            ),
            total_tokens=max(self.total_tokens - previous.total_tokens, 0),
        )


class PublicError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    message: str = Field(min_length=1, max_length=500)
    stage: RunStageName | None = None


class StageSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StageName
    status: StageStatus
    duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    usage: UsageSnapshot = Field(default_factory=UsageSnapshot)


class RunEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    event_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    timestamp: datetime = Field(default_factory=_utc_now)
    event_type: RunEventType
    stage: RunStageName
    status: RunEventStatus
    message: str = Field(min_length=1, max_length=500)
    usage_delta: UsageSnapshot | None = None
    error: PublicError | None = None
    data: dict[str, JsonValue] | None = None

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _as_utc(value)

    @field_validator("data", mode="before")
    @classmethod
    def reject_private_data(cls, value: object) -> object:
        _reject_private_event_data(value)
        return value


class RunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    run_id: UUID
    conversation_id: UUID
    status: RunStatus = "pending"
    started_at: datetime = Field(default_factory=_utc_now)
    duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    requested_thinking: ThinkingLevel
    effective_thinking: EffectiveThinking | None = None
    model_name: str = Field(min_length=1, max_length=200)
    intent: IntentResult | None = None
    selected_skill_id: str | None = Field(default=None, min_length=1, max_length=200)
    intent_stage: StageSnapshot | None = None
    extraction_stage: StageSnapshot | None = None
    events: list[RunEvent] = Field(default_factory=list[RunEvent])
    usage: UsageSnapshot = Field(default_factory=UsageSnapshot)
    validation: ValidationSummary | None = None
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    span_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    logfire_url: HttpUrl | None = None
    error: PublicError | None = None

    @field_validator("started_at")
    @classmethod
    def normalize_started_at(cls, value: datetime) -> datetime:
        return _as_utc(value)


def encode_sse(event: RunEvent) -> str:
    event_copy = event.model_copy(deep=True)
    validated_event = RunEvent.model_validate(event_copy.model_dump(mode="python"))
    payload = validated_event.model_dump(mode="json", exclude_none=True)
    data = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return (
        f"id: {validated_event.event_id}\n"
        f"event: {validated_event.event_type}\n"
        f"data: {data}\n\n"
    )
