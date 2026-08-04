import json
from datetime import UTC, datetime, timedelta, timezone
from typing import cast, get_args
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    IntentResult,
    RouteDecision,
    ThinkingLevel,
)
from app.runtime.events import (
    PUBLIC_EVENT_TYPES,
    PublicError,
    PublicEventData,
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
    "decision.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "stage.completed",
    "output.delta",
    "run.completed",
    "run.failed",
)

INVALID_PUBLIC_EVENT_DATA = (
    pytest.param({"model_response": "placeholder"}, id="model-response"),
    pytest.param({b"api_key": "placeholder"}, id="bytes-key"),
    pytest.param(
        {"details": "SYSTEM PROMPT: placeholder"},
        id="arbitrary-details",
    ),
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
        data=PublicEventData(model="deepseek-v4-flash"),
    )


def _financial_result() -> str:
    return '{"status":"success","data":{"report_name":"资产负债表"}}'


def test_completed_event_exposes_result_format_without_public_validation() -> None:
    event = RunEvent(
        run_id=uuid4(),
        event_type="run.completed",
        stage="run",
        status="completed",
        message="处理完成",
        usage_delta=UsageSnapshot(requests=1),
        data=PublicEventData(
            model_request_count=1,
            run_count=1,
            duration_ms=1,
            result_format="text",
            result=_financial_result(),
        ),
    )

    assert event.data is not None
    assert event.data.result_format == "text"
    assert "validation" not in PublicEventData.model_fields
    assert "validation" not in RunRecord.model_fields


def test_completed_event_requires_result_format() -> None:
    with pytest.raises(ValidationError, match="result_format"):
        RunEvent(
            run_id=uuid4(),
            event_type="run.completed",
            stage="run",
            status="completed",
            message="处理完成",
            usage_delta=UsageSnapshot(requests=1),
            data=PublicEventData(
                model_request_count=1,
                run_count=1,
                duration_ms=1,
                result=_financial_result(),
            ),
        )


def _valid_process_event_payload(event_type: str) -> dict[str, object]:
    intent = IntentResult(
        document_type="Balance_Sheet",
        tag="",
    )
    common: dict[str, object] = {
        "run_id": uuid4(),
        "event_type": event_type,
        "message": "过程事件",
    }
    match event_type:
        case "run.started":
            return {**common, "stage": "run", "status": "running"}
        case "stage.started":
            return {**common, "stage": "intent", "status": "running"}
        case "decision.completed":
            return {
                **common,
                "stage": "intent",
                "status": "completed",
                "data": {
                    "decision": RouteDecision(intent=intent).model_dump(mode="json")
                },
            }
        case "skill.selected":
            return {
                **common,
                "stage": "router",
                "status": "completed",
                "data": {"skill_id": "balance-sheet-extraction"},
            }
        case "capability.loaded":
            return {
                **common,
                "stage": "intent",
                "status": "completed",
                "data": {"capability_id": "document-type-routing"},
            }
        case "model.request.completed":
            return {
                **common,
                "stage": "intent",
                "status": "completed",
                "usage_delta": {"requests": 1},
                "data": {"model_request_count": 1},
            }
        case "stage.completed":
            return {**common, "stage": "extraction", "status": "completed"}
        case _:
            raise AssertionError(f"unsupported process event fixture: {event_type}")


PROCESS_EVENT_TYPES = (
    "run.started",
    "stage.started",
    "decision.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "stage.completed",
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


@pytest.mark.parametrize("invalid_data", INVALID_PUBLIC_EVENT_DATA)
def test_sse_revalidation_rejects_untyped_event_data(
    sample_stage_event: RunEvent,
    invalid_data: object,
) -> None:
    event = sample_stage_event.model_copy(update={"data": invalid_data})

    with pytest.raises(ValidationError):
        encode_sse(event)


@pytest.mark.parametrize("invalid_data", INVALID_PUBLIC_EVENT_DATA)
def test_run_event_constructor_rejects_untyped_event_data(invalid_data: object) -> None:
    with pytest.raises(ValidationError):
        RunEvent.model_validate(
            {
                "run_id": uuid4(),
                "event_type": "run.completed",
                "stage": "run",
                "status": "completed",
                "message": "运行完成",
                "data": invalid_data,
            }
        )


def test_public_event_data_has_only_planned_typed_fields() -> None:
    expected_fields = {
        "trace_available",
        "conversation_id",
        "model",
        "requested_thinking",
        "effective_thinking",
        "intent",
        "decision",
        "skill_id",
        "capability_id",
        "model_request_count",
        "run_count",
        "duration_ms",
        "result_format",
        "result",
        "warnings",
        "partial",
        "delta",
    }
    intent = IntentResult(
        document_type="Balance_Sheet",
        tag="",
    )
    result = _financial_result()

    data = PublicEventData(
        trace_available=True,
        conversation_id=uuid4(),
        model="deepseek-v4-flash",
        requested_thinking=ThinkingLevel.HIGH,
        effective_thinking="high",
        intent=intent,
        skill_id="balance-sheet-extraction",
        capability_id="balance-sheet-extraction",
        model_request_count=2,
        run_count=2,
        duration_ms=12.5,
        result_format="text",
        result=result,
    )

    assert set(PublicEventData.model_fields) == expected_fields
    assert data.trace_available is True
    assert data.intent is intent
    assert data.result_format == "text"
    assert data.result == result


@pytest.mark.parametrize(
    "invalid_data",
    (
        {"model_request_count": -1},
        {"run_count": -1},
        {"duration_ms": -1},
        {"duration_ms": float("nan")},
        {"model": "model name with spaces"},
    ),
)
def test_public_event_data_rejects_invalid_public_fields(
    invalid_data: object,
) -> None:
    with pytest.raises(ValidationError):
        PublicEventData.model_validate(invalid_data)


def test_run_event_rejects_non_typed_data_objects() -> None:
    common: dict[str, object] = {
        "run_id": uuid4(),
        "event_type": "run.completed",
        "stage": "run",
        "status": "completed",
        "message": "运行完成",
    }

    with pytest.raises(ValidationError):
        RunEvent.model_validate(
            {**common, "data": {"model": SecretStr("placeholder")}}
        )

    with pytest.raises(ValidationError):
        RunEvent.model_validate({**common, "data": object()})


def test_run_record_rejects_events_from_another_run() -> None:
    run_id = uuid4()
    with pytest.raises(ValidationError, match="event run_id"):
        RunRecord(
            run_id=run_id,
            conversation_id=uuid4(),
            status="running",
            requested_thinking=ThinkingLevel.LOW,
            model_name="deepseek-v4-flash",
            events=[
                RunEvent(
                    run_id=uuid4(),
                    event_type="run.started",
                    stage="run",
                    status="running",
                    message="运行开始",
                )
            ],
        )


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


@pytest.mark.parametrize(
    "invalid_event",
    (
        {
            "usage_delta": None,
            "data": {"model_request_count": 1},
        },
        {
            "usage_delta": {"requests": 2},
            "data": {"model_request_count": 2},
        },
        {
            "usage_delta": {"requests": 1},
            "data": None,
        },
    ),
    ids=["missing-usage", "non-unit-request-delta", "missing-request-count"],
)
def test_model_request_completed_requires_single_request_usage_contract(
    invalid_event: dict[str, object],
) -> None:
    with pytest.raises(ValidationError, match="model.request.completed"):
        RunEvent.model_validate(
            {
                "run_id": uuid4(),
                "event_type": "model.request.completed",
                "stage": "intent",
                "status": "completed",
                "message": "模型请求已完成",
                **invalid_event,
            }
        )


@pytest.mark.parametrize(
    "invalid_event",
    (
        {
            "event_type": "run.completed",
            "status": "completed",
            "usage_delta": None,
            "data": None,
        },
        {
            "event_type": "run.completed",
            "status": "completed",
            "usage_delta": {"requests": 1},
            "data": {
                "model_request_count": 2,
                "run_count": 1,
                "duration_ms": 1,
                "result_format": "text",
                "result": _financial_result(),
            },
        },
        {
            "event_type": "run.completed",
            "status": "completed",
            "usage_delta": {"requests": 1},
            "data": {
                "model_request_count": 1,
                "run_count": 1,
                "duration_ms": 1,
            },
        },
        {
            "event_type": "run.failed",
            "status": "failed",
            "usage_delta": {"requests": 1},
            "data": {
                "model_request_count": 1,
                "run_count": 1,
                "duration_ms": 1,
            },
        },
    ),
    ids=["missing-metrics", "request-count-mismatch", "missing-result", "missing-error"],
)
def test_terminal_events_require_authoritative_snapshot_contract(
    invalid_event: dict[str, object],
) -> None:
    with pytest.raises(ValidationError, match=r"run\.(completed|failed)"):
        RunEvent.model_validate(
            {
                "run_id": uuid4(),
                "stage": "run",
                "message": "终态",
                **invalid_event,
            }
        )


@pytest.mark.parametrize(
    "override",
    (
        {"stage": "run"},
        {"status": "running"},
        {"data": {"model_request_count": 0}},
        {
            "error": {
                "code": "internal_error",
                "message": "处理失败，请稍后重试",
                "stage": "intent",
            }
        },
        {
            "data": {
            "model_request_count": 1,
            "result_format": "text",
                "result": _financial_result(),
            }
        },
    ),
    ids=["wrong-stage", "wrong-status", "zero-count", "has-error", "has-result"],
)
def test_model_request_completed_rejects_semantic_contradictions(
    override: dict[str, object],
) -> None:
    event: dict[str, object] = {
        "run_id": uuid4(),
        "event_type": "model.request.completed",
        "stage": "intent",
        "status": "completed",
        "message": "模型请求已完成",
        "usage_delta": {"requests": 1},
        "data": {"model_request_count": 1},
    }
    event.update(override)

    with pytest.raises(ValidationError, match="model.request.completed"):
        RunEvent.model_validate(event)


@pytest.mark.parametrize(
    "override",
    (
        {"stage": "intent"},
        {"status": "failed"},
    ),
    ids=["wrong-stage", "wrong-status"],
)
def test_run_completed_rejects_semantic_contradictions(
    override: dict[str, object],
) -> None:
    event: dict[str, object] = {
        "run_id": uuid4(),
        "event_type": "run.completed",
        "stage": "run",
        "status": "completed",
        "message": "处理完成",
        "usage_delta": {"requests": 1},
        "data": {
            "model_request_count": 1,
            "run_count": 1,
            "duration_ms": 1,
            "result_format": "text",
                "result": _financial_result(),
        },
    }
    event.update(override)

    with pytest.raises(ValidationError, match="run.completed"):
        RunEvent.model_validate(event)


def test_run_completed_accepts_safe_result_warnings() -> None:
    event = RunEvent.model_validate(
        {
            "run_id": uuid4(),
            "event_type": "run.completed",
            "stage": "run",
            "status": "completed",
            "message": "处理完成",
            "usage_delta": {"requests": 2},
            "data": {
                "model_request_count": 2,
                "run_count": 2,
                "duration_ms": 1,
                "result_format": "text",
                "result": "截断结果",
                "warnings": [
                    {
                        "code": "model_output_truncated",
                        "message": "模型输出达到长度上限，结果可能不完整",
                        "stage": "extraction",
                    }
                ],
            },
        }
    )

    assert event.data is not None
    assert event.data.warnings is not None
    assert event.data.warnings[0].code == "model_output_truncated"


def test_run_failed_rejects_completed_status_but_keeps_specific_failure_stage() -> None:
    common: dict[str, object] = {
        "run_id": uuid4(),
        "event_type": "run.failed",
        "stage": "intent",
        "message": "意图识别失败",
        "usage_delta": {"requests": 1},
        "error": {
            "code": "intent_run_failed",
            "message": "意图识别失败",
            "stage": "intent",
        },
        "data": {
            "model_request_count": 1,
            "run_count": 1,
            "duration_ms": 1,
        },
    }

    with pytest.raises(ValidationError, match="run.failed"):
        RunEvent.model_validate({**common, "status": "completed"})

    event = RunEvent.model_validate({**common, "status": "failed"})
    assert event.stage == "intent"


@pytest.mark.parametrize("event_type", PROCESS_EVENT_TYPES)
@pytest.mark.parametrize("forbidden_field", ("error", "result"))
def test_nonterminal_process_events_reject_error_and_result(
    event_type: str,
    forbidden_field: str,
) -> None:
    payload = _valid_process_event_payload(event_type)
    if forbidden_field == "error":
        payload["error"] = {
            "code": "internal_error",
            "message": "处理失败，请稍后重试",
            "stage": "run",
        }
    else:
        data = cast(dict[str, object], payload.setdefault("data", {}))
        data["result"] = _financial_result()

    with pytest.raises(ValidationError, match=event_type.replace(".", r"\.")):
        RunEvent.model_validate(payload)


@pytest.mark.parametrize(
    ("event_type", "override"),
    (
        ("run.started", {"stage": "intent"}),
        ("run.started", {"status": "completed"}),
        ("stage.started", {"stage": "router"}),
        ("stage.started", {"status": "completed"}),
        ("decision.completed", {"stage": "router"}),
        ("decision.completed", {"status": "running"}),
        ("decision.completed", {"data": None}),
        ("skill.selected", {"stage": "intent"}),
        ("skill.selected", {"status": "running"}),
        ("skill.selected", {"data": None}),
        ("capability.loaded", {"stage": "router"}),
        ("capability.loaded", {"status": "running"}),
        ("capability.loaded", {"data": None}),
        ("stage.completed", {"stage": "router"}),
        ("stage.completed", {"status": "running"}),
    ),
)
def test_process_event_types_reject_invalid_stage_status_or_required_data(
    event_type: str,
    override: dict[str, object],
) -> None:
    payload = _valid_process_event_payload(event_type)
    payload.update(override)

    with pytest.raises(ValidationError, match=event_type.replace(".", r"\.")):
        RunEvent.model_validate(payload)


def test_run_record_reuses_business_models_and_only_accepts_public_statuses() -> None:
    intent = IntentResult(
        document_type="Balance_Sheet",
        tag="",
    )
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
        requested_thinking=ThinkingLevel.LOW,
        effective_thinking="low",
        model_name="deepseek-v4-flash",
        intent=intent,
        selected_skill_id="balance-sheet-extraction",
        intent_stage=stage,
        error=PublicError(code="none", message="无错误", stage="run"),
    )

    assert record.intent is intent
    assert "validation" not in RunRecord.model_fields
    assert record.requested_thinking is ThinkingLevel.LOW
    assert record.effective_thinking == "low"
    assert record.intent_stage is stage
    assert {
        "prompt",
        "message",
        "document_text",
        "skill_content",
        "raw_model_output",
        "thinking_content",
    }.isdisjoint(RunRecord.model_fields)

    with pytest.raises(ValidationError, match="status"):
        RunRecord(
            run_id=uuid4(),
            conversation_id=uuid4(),
            status="unknown",  # pyright: ignore[reportArgumentType]
            requested_thinking=ThinkingLevel.LOW,
            model_name="deepseek-v4-flash",
        )


def test_public_event_data_exposes_trace_availability_without_a_second_run_id() -> None:
    assert "trace_available" in PublicEventData.model_fields
    assert "persisted_run_id" not in PublicEventData.model_fields

    data = PublicEventData.model_validate({"trace_available": True})

    assert data.model_dump(exclude_none=True) == {"trace_available": True}


def test_stage_duration_cannot_be_negative() -> None:
    with pytest.raises(ValidationError, match="duration_ms"):
        StageSnapshot(
            name="extraction",
            status="failed",
            duration_ms=-1,
        )
