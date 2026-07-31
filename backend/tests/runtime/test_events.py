import json
from datetime import UTC, datetime, timedelta, timezone
from typing import get_args
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    IntentResult,
    MaterialType,
    ThinkingLevel,
    ValidationSummary,
)
from app.runtime.events import (
    PUBLIC_EVENT_TYPES,
    PublicError,
    RunEvent,
    RunEventType,
    RunRecord,
    StageSnapshot,
    UsageSnapshot,
    encode_sse,
)

EXPECTED_EVENT_TYPES = (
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

PRIVATE_EVENT_KEY_VARIANTS = (
    "api_key",
    "apiKey",
    "ApiKey",
    "APIKey",
    "API-Key",
    "api key",
    "apikey",
    "APIKEY",
    "document_payload",
    "documentPayload",
    "DocumentPayload",
    "document-payload",
    "document payload",
    "documentpayload",
    "DOCUMENTPAYLOAD",
    "prompt",
    "system_prompt",
    "systemPrompt",
    "SystemPrompt",
    "system-prompt",
    "system prompt",
    "systemprompt",
    "SYSTEMPROMPT",
    "skill_content",
    "skillContent",
    "SkillContent",
    "skill-instructions",
    "skill instructions",
    "skillcontent",
    "SKILLCONTENT",
    "SKILLINSTRUCTIONS",
    "chain_of_thought",
    "chainOfThought",
    "ChainOfThought",
    "chain-of-thought",
    "chain of thought",
    "chainofthought",
    "CHAINOFTHOUGHT",
    "reasoning",
    "reasoningcontent",
    "REASONINGTEXT",
    "thinking_content",
    "thinkingContent",
    "ThinkingContent",
    "thinking-content",
    "thinking content",
    "thinkingcontent",
    "THINKINGCONTENT",
    "rawModelOutput",
)

PUBLIC_METADATA_KEYS = (
    "thinking_level",
    "requestedThinking",
    "effective-thinking",
    "message",
    "stage_message",
    "skill_id",
    "selectedSkillId",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "model",
    "skill_selected",
    "inputtokens",
    "outputtokens",
    "totaltokens",
    "thinkinglevel",
    "requestedthinking",
    "effectivethinking",
    "selectedskillid",
    "skillselected",
)


@pytest.fixture
def sample_stage_event() -> RunEvent:
    return RunEvent(
        event_id=uuid4(),
        run_id=uuid4(),
        event_type="stage.started",
        stage="intent",
        status="running",
        message="正在执行意图识别",
        data={"phase": "intent"},
    )


def test_public_event_types_match_the_complete_stable_contract() -> None:
    assert PUBLIC_EVENT_TYPES == EXPECTED_EVENT_TYPES
    assert get_args(RunEventType) == EXPECTED_EVENT_TYPES


def test_run_event_defaults_to_a_utc_timestamp(sample_stage_event: RunEvent) -> None:
    assert sample_stage_event.timestamp.tzinfo is UTC
    assert sample_stage_event.timestamp.utcoffset() == timedelta(0)


def test_run_event_normalizes_aware_timestamps_and_rejects_naive_ones() -> None:
    source = datetime(2026, 8, 1, 16, 0, tzinfo=timezone(timedelta(hours=8)))
    event = RunEvent(
        run_id=uuid4(),
        timestamp=source,
        event_type="run.started",
        stage="run",
        status="running",
        message="运行开始",
    )

    assert event.timestamp == datetime(2026, 8, 1, 8, 0, tzinfo=UTC)
    assert event.timestamp.tzinfo is UTC

    with pytest.raises(ValidationError, match="timezone-aware"):
        RunEvent(
            run_id=uuid4(),
            timestamp=datetime(2026, 8, 1, 8, 0),
            event_type="run.started",
            stage="run",
            status="running",
            message="运行开始",
        )


def test_sse_frame_is_single_line_json_with_a_blank_line_terminator(
    sample_stage_event: RunEvent,
) -> None:
    event = sample_stage_event.model_copy(update={"message": "第一行\n第二行"})

    frame = encode_sse(event)

    assert frame.startswith(f"id: {event.event_id}\n")
    assert f"event: {event.event_type}\n" in frame
    assert frame.endswith("\n\n")
    assert "\r" not in frame
    data_lines = [line for line in frame.splitlines() if line.startswith("data: ")]
    assert len(data_lines) == 1
    payload = json.loads(data_lines[0].removeprefix("data: "))
    assert payload == event.model_dump(mode="json", exclude_none=True)


@pytest.mark.parametrize("private_key", PRIVATE_EVENT_KEY_VARIANTS)
def test_sse_frame_never_contains_private_payload(
    sample_stage_event: RunEvent,
    private_key: str,
) -> None:
    assert sample_stage_event.data is not None
    sample_stage_event.data["nested"] = [
        {"details": {private_key: "placeholder"}}
    ]

    with pytest.raises(ValidationError, match="private field"):
        encode_sse(sample_stage_event)


@pytest.mark.parametrize("private_key", PRIVATE_EVENT_KEY_VARIANTS)
def test_run_event_rejects_nested_private_key_variants(private_key: str) -> None:
    with pytest.raises(ValidationError, match="private field"):
        RunEvent(
            run_id=uuid4(),
            event_type="run.completed",
            stage="run",
            status="completed",
            message="运行完成",
            data={"outer": [{"inner": {private_key: "placeholder"}}]},
        )


@pytest.mark.parametrize("public_key", PUBLIC_METADATA_KEYS)
def test_run_event_allows_public_metadata_keys(public_key: str) -> None:
    event = RunEvent(
        run_id=uuid4(),
        event_type="stage.completed",
        stage="intent",
        status="completed",
        message="阶段完成",
        data={"metadata": {public_key: "placeholder"}},
    )

    assert event.data is not None
    metadata = event.data["metadata"]
    assert isinstance(metadata, dict)
    assert public_key in metadata


def test_run_event_rejects_non_json_objects() -> None:
    common = {
        "run_id": uuid4(),
        "event_type": "run.completed",
        "stage": "run",
        "status": "completed",
        "message": "运行完成",
    }

    with pytest.raises(ValidationError, match="valid JSON value"):
        RunEvent(**common, data={"token": SecretStr("placeholder")})  # pyright: ignore[reportArgumentType]

    with pytest.raises(ValidationError, match="valid JSON value"):
        RunEvent(**common, data={"value": object()})  # pyright: ignore[reportArgumentType]


def test_usage_snapshot_uses_run_usage_total_without_adding_cache_twice() -> None:
    usage = RunUsage(
        requests=2,
        tool_calls=1,
        input_tokens=100,
        output_tokens=40,
        cache_read_tokens=30,
        cache_write_tokens=20,
    )

    snapshot = UsageSnapshot.from_usage(usage)

    assert set(UsageSnapshot.model_fields) == {
        "requests",
        "tool_calls",
        "input_tokens",
        "output_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "total_tokens",
    }
    assert snapshot == UsageSnapshot(
        requests=2,
        tool_calls=1,
        input_tokens=100,
        output_tokens=40,
        cache_read_tokens=30,
        cache_write_tokens=20,
        total_tokens=140,
    )
    assert snapshot.total_tokens == usage.total_tokens


def test_usage_delta_is_fieldwise_and_never_negative() -> None:
    previous = UsageSnapshot(
        requests=2,
        tool_calls=2,
        input_tokens=80,
        output_tokens=30,
        cache_read_tokens=20,
        cache_write_tokens=15,
        total_tokens=110,
    )
    current = UsageSnapshot(
        requests=3,
        tool_calls=1,
        input_tokens=120,
        output_tokens=50,
        cache_read_tokens=18,
        cache_write_tokens=25,
        total_tokens=170,
    )

    assert current.delta_from(previous) == UsageSnapshot(
        requests=1,
        tool_calls=0,
        input_tokens=40,
        output_tokens=20,
        cache_read_tokens=0,
        cache_write_tokens=10,
        total_tokens=60,
    )
    assert previous.delta_from(current) == UsageSnapshot(
        tool_calls=1,
        cache_read_tokens=2,
    )


def test_run_record_reuses_business_models_and_only_accepts_public_statuses() -> None:
    intent = IntentResult(
        document_type=MaterialType.BALANCE_SHEET,
        confidence=0.98,
        reason_summary="材料属于资产负债表",
    )
    validation = ValidationSummary(status="passed", checks=[])
    stage = StageSnapshot(
        name="intent",
        status="completed",
        duration_ms=12.5,
        usage=UsageSnapshot(requests=1, input_tokens=10, output_tokens=2, total_tokens=12),
    )
    record = RunRecord(
        run_id=uuid4(),
        conversation_id=uuid4(),
        status="completed",
        requested_thinking=ThinkingLevel.MEDIUM,
        effective_thinking="medium",
        model_name="deepseek-v4-flash",
        intent=intent,
        selected_skill_id="balance-sheet-extraction",
        intent_stage=stage,
        validation=validation,
        error=PublicError(code="none", message="无错误", stage="run"),
    )

    assert record.intent is intent
    assert record.validation is validation
    assert record.requested_thinking is ThinkingLevel.MEDIUM
    assert record.effective_thinking == "medium"
    assert record.intent_stage is stage
    assert {
        "prompt",
        "message",
        "document_payload",
        "skill_content",
        "raw_model_output",
        "thinking_content",
    }.isdisjoint(RunRecord.model_fields)

    with pytest.raises(ValidationError, match="status"):
        RunRecord(
            run_id=uuid4(),
            conversation_id=uuid4(),
            status="unknown",  # pyright: ignore[reportArgumentType]
            requested_thinking=ThinkingLevel.MEDIUM,
            model_name="deepseek-v4-flash",
        )


def test_stage_duration_cannot_be_negative() -> None:
    with pytest.raises(ValidationError, match="duration_ms"):
        StageSnapshot(
            name="extraction",
            status="failed",
            duration_ms=-1,
        )
