import json
from datetime import UTC, datetime
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    DirectAnswerResult,
    FetchResult,
    IntentResult,
    ResultFormat,
    ThinkingLevel,
)
from app.runtime.model import EffectiveThinking

RunEventType = Literal[
    "run.started",
    "stage.started",
    "intent.completed",
    "direct_answer.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "stage.completed",
    "output.snapshot",
    "output.delta",
    "run.completed",
    "run.failed",
]

PUBLIC_EVENT_TYPES: tuple[RunEventType, ...] = (
    "run.started",
    "stage.started",
    "intent.completed",
    "direct_answer.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "stage.completed",
    "output.snapshot",
    "output.delta",
    "run.completed",
    "run.failed",
)

_NONTERMINAL_PROCESS_EVENT_TYPES = frozenset(
    {
        "run.started",
        "stage.started",
        "intent.completed",
        "direct_answer.completed",
        "skill.selected",
        "capability.loaded",
        "model.request.completed",
        "stage.completed",
    }
)

RunStatus = Literal["pending", "running", "completed", "failed", "cancelled"]
RunStageName = Literal["run", "intent", "router", "extraction"]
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


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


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


class PublicEventData(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    trace_available: bool | None = None
    conversation_id: UUID | None = None
    model: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$",
    )
    requested_thinking: ThinkingLevel | None = None
    effective_thinking: EffectiveThinking | None = None
    intent: IntentResult | None = None
    skill_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )
    capability_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )
    model_request_count: int | None = Field(default=None, ge=0)
    run_count: int | None = Field(default=None, ge=0)
    duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    result_format: ResultFormat | None = None
    result: FetchResult | None = None
    partial: bool | None = None
    delta: str | None = None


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
    data: PublicEventData | None = None

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return _as_utc(value)

    @model_validator(mode="after")
    def validate_event_contract(self) -> Self:
        if self.event_type in _NONTERMINAL_PROCESS_EVENT_TYPES:
            if self.error is not None:
                raise ValueError(f"{self.event_type} must not include error")
            if self.data is not None and self.data.result is not None:
                raise ValueError(f"{self.event_type} must not include data.result")

        if self.event_type == "run.started" and (
            self.stage != "run" or self.status != "running"
        ):
            raise ValueError("run.started requires run stage and running status")

        if self.event_type == "stage.started" and (
            self.stage not in {"intent", "extraction"}
            or self.status != "running"
        ):
            raise ValueError(
                "stage.started requires a runnable stage and running status"
            )

        if self.event_type == "intent.completed":
            if self.stage != "intent" or self.status != "completed":
                raise ValueError(
                    "intent.completed requires intent stage and completed status"
                )
            if self.data is None or self.data.intent is None:
                raise ValueError("intent.completed requires data.intent")

        if self.event_type == "direct_answer.completed" and (
            self.stage != "router" or self.status != "completed"
        ):
            raise ValueError(
                "direct_answer.completed requires router stage and completed status"
            )

        if self.event_type == "skill.selected":
            if self.stage != "router" or self.status != "completed":
                raise ValueError(
                    "skill.selected requires router stage and completed status"
                )
            if self.data is None or self.data.skill_id is None:
                raise ValueError("skill.selected requires data.skill_id")

        if self.event_type == "capability.loaded":
            if (
                self.stage not in {"intent", "extraction"}
                or self.status != "completed"
            ):
                raise ValueError(
                    "capability.loaded requires an agent stage and completed status"
                )
            if self.data is None or self.data.capability_id is None:
                raise ValueError("capability.loaded requires data.capability_id")

        if self.event_type == "model.request.completed":
            if self.stage not in {"intent", "extraction"}:
                raise ValueError(
                    "model.request.completed requires intent or extraction stage"
                )
            if self.status != "completed":
                raise ValueError("model.request.completed requires completed status")
            if self.usage_delta is None or self.usage_delta.requests != 1:
                raise ValueError(
                    "model.request.completed requires a one-request usage_delta"
                )
            if (
                self.data is None
                or self.data.model_request_count is None
                or self.data.model_request_count < 1
            ):
                raise ValueError(
                    "model.request.completed requires positive data.model_request_count"
                )
            if self.error is not None:
                raise ValueError("model.request.completed must not include error")
            if self.data.result is not None:
                raise ValueError("model.request.completed must not include data.result")

        if self.event_type == "stage.completed" and (
            self.stage not in {"intent", "extraction"}
            or self.status != "completed"
        ):
            raise ValueError(
                "stage.completed requires a runnable stage and completed status"
            )

        if self.event_type == "output.snapshot":
            if self.stage != "extraction" or self.status != "running":
                raise ValueError(
                    "output.snapshot requires extraction stage and running status"
                )
            if (
                self.data is None
                or self.data.result_format != "json"
                or self.data.partial is not True
                or not isinstance(self.data.result, dict)
                or self.data.delta is not None
            ):
                raise ValueError(
                    "output.snapshot requires a partial JSON object without delta"
                )
            if self.error is not None or self.usage_delta is not None:
                raise ValueError("output.snapshot must not include error or usage")

        if self.event_type == "output.delta":
            if self.stage != "extraction" or self.status != "running":
                raise ValueError(
                    "output.delta requires extraction stage and running status"
                )
            if (
                self.data is None
                or self.data.result_format not in {"markdown", "text"}
                or self.data.partial is not True
                or not self.data.delta
                or self.data.result is not None
            ):
                raise ValueError(
                    "output.delta requires a partial text delta without result"
                )
            if self.error is not None or self.usage_delta is not None:
                raise ValueError("output.delta must not include error or usage")

        if self.event_type in {"run.completed", "run.failed"}:
            if self.usage_delta is None or self.data is None:
                raise ValueError(
                    f"{self.event_type} requires usage_delta and terminal data"
                )
            if (
                self.data.model_request_count is None
                or self.data.run_count is None
                or self.data.duration_ms is None
            ):
                raise ValueError(
                    f"{self.event_type} requires terminal metrics"
                )
            if self.data.model_request_count != self.usage_delta.requests:
                raise ValueError(
                    f"{self.event_type} model_request_count must match usage requests"
                )

        if self.event_type == "run.completed":
            if self.stage != "run" or self.status != "completed":
                raise ValueError(
                    "run.completed requires run stage and completed status"
                )
            if self.data is None or self.data.result is None:
                raise ValueError("run.completed requires data.result")
            if self.data.result_format is None:
                raise ValueError("run.completed requires data.result_format")
            is_direct_answer = isinstance(self.data.result, DirectAnswerResult) or (
                isinstance(self.data.result, dict)
                and self.data.result.get("result_type") == "direct_answer"
            )
            if is_direct_answer:
                if self.data.result_format != "text":
                    raise ValueError("direct answer requires text result_format")
            elif isinstance(self.data.result, dict):
                if self.data.result_format != "json":
                    raise ValueError("JSON result requires json result_format")
            elif self.data.result_format not in {"markdown", "text"}:
                raise ValueError("text result requires markdown or text result_format")
            if self.error is not None:
                raise ValueError("run.completed must not include error")
            if self.data.partial is not None or self.data.delta is not None:
                raise ValueError("run.completed must not include partial output fields")

        if self.event_type == "run.failed":
            if self.status not in {"failed", "cancelled"}:
                raise ValueError("run.failed requires failed or cancelled status")
            if self.error is None:
                raise ValueError("run.failed requires error")
            if self.data is not None and self.data.result is not None:
                raise ValueError("run.failed must not include data.result")
            if self.data is not None and self.data.result_format is not None:
                raise ValueError("run.failed must not include data.result_format")
            if self.data is not None and (
                self.data.partial is not None or self.data.delta is not None
            ):
                raise ValueError("run.failed must not include partial output fields")

        return self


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
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    span_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    logfire_url: HttpUrl | None = None
    error: PublicError | None = None

    @field_validator("started_at")
    @classmethod
    def normalize_started_at(cls, value: datetime) -> datetime:
        return _as_utc(value)

    @model_validator(mode="after")
    def validate_event_run_ids(self) -> Self:
        if any(event.run_id != self.run_id for event in self.events):
            raise ValueError("event run_id must match RunRecord run_id")
        return self


def encode_sse(event: RunEvent) -> str:
    event_copy = event.model_copy(deep=True)
    validated_event = RunEvent.model_validate(
        event_copy.model_dump(mode="python", warnings="none")
    )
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
