import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, cast
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    DirectAnswerReason,
    DirectAnswerResult,
    FetchDecision,
    FetchRunRequest,
    IntentResult,
    MaterialType,
    ModelDirectAnswerResult,
    OtherTag,
    RespondDecision,
    RouteDecision,
    ThinkingLevel,
)
from app.agents.fetch.router import FetchRoute, FetchRouteTable
from app.agents.fetch.runner import FetchAgentRunner
from app.core.errors import (
    AppError,
    ClientDisconnectedError,
    ExtractionRunFailedError,
    IntentRunFailedError,
    InternalError,
    ModelNotConfiguredError,
    RunNotFoundError,
)
from app.core.errors import TestCaseNotFoundError as _TestCaseNotFoundError
from app.observability.tracing import TraceHandle, TraceManager
from app.runtime.events import (
    PublicEventData,
    RunEvent,
    RunRecord,
    UsageSnapshot,
)
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import (
    BusinessRuntimeRunResult,
    PydanticFetchRuntime,
    RuntimeRunResult,
)
from app.stores.memory import (
    InMemoryConversationStore,
    InMemoryRunStore,
    RunStore,
)

ExternalEmitter = Callable[[RunEvent], Awaitable[None] | None]


def _balance_sheet_result() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "report_name": "资产负债表",
            "year_data": [{"report_year": "2025", "Total_Assets": 100.0}],
        },
    }


@pytest.fixture
def balance_intent() -> IntentResult:
    return IntentResult(
        document_type=MaterialType.BALANCE_SHEET,
        confidence=0.99,
        reason_summary="资产负债表",
    )


@pytest.fixture
def invoice_intent() -> IntentResult:
    return IntentResult(
        document_type=MaterialType.VALUE_ADDED_INVOICE,
        confidence=0.98,
        reason_summary="增值税发票",
    )


@pytest.fixture
def unbalanced_result() -> dict[str, Any]:
    return _balance_sheet_result()


@pytest.fixture
def sample_request() -> FetchRunRequest:
    return FetchRunRequest(
        message="请提取这份材料",
        document_text='{"标题":"资产负债表","页码":1}',
        thinking_level=ThinkingLevel.LOW,
    )


class FakeRuntime:
    def __init__(
        self,
        intent_output: FetchDecision,
        extraction_output: dict[str, Any] | str,
    ) -> None:
        self.intent_output = intent_output
        self.extraction_output = extraction_output
        self.intent_error: BaseException | None = None
        self.extraction_error: BaseException | None = None
        self.intent_usage = RunUsage(requests=2, input_tokens=10, output_tokens=5)
        self.extraction_usage = RunUsage(requests=2, input_tokens=20, output_tokens=10)
        self.calls: list[tuple[str, str, str]] = []
        self.prompts: list[str] = []
        self.usage_objects: list[RunUsage] = []
        self.emit_output_preview = False

    async def run_intent(
        self,
        *,
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: Callable[[RunEvent], Awaitable[None]],
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[FetchDecision]:
        assert run_id is not None
        self.calls.append(("intent", "document-type-routing", thinking_level.value))
        self.prompts.append(prompt)
        self.usage_objects.append(usage)
        if self.intent_error is not None:
            raise self.intent_error
        delta = self.intent_usage
        usage.incr(delta)
        await emit(
            RunEvent(
                run_id=run_id,
                event_type="capability.loaded",
                stage="intent",
                status="completed",
                message="已加载 document-type-routing",
                data=PublicEventData(capability_id="document-type-routing"),
            )
        )
        return RuntimeRunResult(
            output=self.intent_output,
            usage_delta=UsageSnapshot.from_usage(delta),
            loaded_capabilities={"document-type-routing"},
            model_request_count=2,
        )

    async def run_extraction(
        self,
        *,
        route: FetchRoute,
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: Callable[[RunEvent], Awaitable[None]],
        run_id: UUID | None = None,
    ) -> BusinessRuntimeRunResult:
        assert run_id is not None
        self.calls.append(("extraction", route.skill_id, thinking_level.value))
        self.prompts.append(prompt)
        self.usage_objects.append(usage)
        if self.extraction_error is not None:
            raise self.extraction_error
        delta = self.extraction_usage
        usage.incr(delta)
        await emit(
            RunEvent(
                run_id=run_id,
                event_type="capability.loaded",
                stage="extraction",
                status="completed",
                message=f"已加载 {route.skill_id}",
                data=PublicEventData(capability_id=route.skill_id),
            )
        )
        if self.emit_output_preview:
            await emit(
                RunEvent(
                    run_id=run_id,
                    event_type="output.snapshot",
                    stage="extraction",
                    status="running",
                    message="正在生成 JSON",
                    data=PublicEventData(
                        result_format="json",
                        partial=True,
                        result={"status": "partial"},
                    ),
                )
            )
        output = self.extraction_output
        if isinstance(output, str):
            return RuntimeRunResult(
                output=output,
                usage_delta=UsageSnapshot.from_usage(delta),
                loaded_capabilities={route.skill_id},
                model_request_count=2,
            )
        return RuntimeRunResult(
            output=output,
            usage_delta=UsageSnapshot.from_usage(delta),
            loaded_capabilities={route.skill_id},
            model_request_count=2,
        )


class FakeThinkingResolver:
    def __init__(self, effective: str | None = "low") -> None:
        self.effective = effective
        self.calls: list[ThinkingLevel] = []

    def effective_thinking(self, level: ThinkingLevel) -> str | None:
        self.calls.append(level)
        return self.effective


class FakeTraceManager:
    def __init__(
        self,
        logfire_url_template: str = "https://trace.example/{run_id}",
    ) -> None:
        self.run_ids: list[str] = []
        self.logfire_url_template = logfire_url_template

    @asynccontextmanager
    async def run_span(self, run_id: str) -> AsyncGenerator[TraceHandle]:
        self.run_ids.append(run_id)
        yield TraceHandle(
            trace_id="1" * 32,
            span_id="2" * 16,
            logfire_url=self.logfire_url_template.format(run_id=run_id),
        )


@pytest.fixture
def fake_runtime(
    balance_intent: IntentResult,
    unbalanced_result: dict[str, Any],
) -> FakeRuntime:
    return FakeRuntime(RouteDecision(intent=balance_intent), unbalanced_result)


@pytest.fixture
def route_table() -> FetchRouteTable:
    return FetchRouteTable.load(Path("config/fetch-routes.yml"))


@pytest.fixture
def run_store() -> InMemoryRunStore:
    return InMemoryRunStore()


@pytest.fixture
def conversation_store() -> InMemoryConversationStore:
    return InMemoryConversationStore()


@pytest.fixture
def thinking_resolver() -> FakeThinkingResolver:
    return FakeThinkingResolver()


@pytest.fixture
def trace_manager() -> FakeTraceManager:
    return FakeTraceManager()


@pytest.fixture
def fetch_runner(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    run_store: InMemoryRunStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
) -> FetchAgentRunner:
    return FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=run_store,
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )


@pytest.fixture
def emitted_events() -> list[RunEvent]:
    return []


async def _stored_record(
    store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> RunRecord:
    assert emitted_events
    record = await store.get(emitted_events[0].run_id)
    assert record is not None
    return record


async def test_success_runs_intent_then_one_business_skill(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
) -> None:
    result = await fetch_runner.run(sample_request, emit=AsyncMock())

    assert fake_runtime.calls == [
        ("intent", "document-type-routing", "low"),
        ("extraction", "balance-sheet-extraction", "low"),
    ]
    assert result == _balance_sheet_result()


async def test_direct_answer_completes_after_one_run(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.intent_output = RespondDecision(
        response=ModelDirectAnswerResult(
            reason=DirectAnswerReason.CHAT,
            answer="我可以识别材料并提取结构化数据。",
        )
    )

    result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert isinstance(result, DirectAnswerResult)
    assert result.result_type == "direct_answer"
    assert result.reason is DirectAnswerReason.CHAT
    assert [call[0] for call in fake_runtime.calls] == ["intent"]
    record = await _stored_record(run_store, emitted_events)
    assert record.status == "completed"
    assert record.extraction_stage is None
    completed = record.events[-1]
    assert completed.event_type == "run.completed"
    assert completed.data is not None
    assert completed.data.run_count == 1
    assert completed.data.model_request_count == record.usage.requests == 2
    assert isinstance(completed.data.result, DirectAnswerResult)
    assert completed.data.result.model_dump() == result.model_dump()
    assert completed.data.result_format == "text"
    direct_event = next(
        event for event in record.events if event.event_type == "direct_answer.completed"
    )
    assert direct_event.data is None or direct_event.data.result is None


@pytest.mark.parametrize("document_text", [None, "", " \t\r\n"])
async def test_blank_document_route_decision_is_forced_to_missing_document_answer(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    balance_intent: IntentResult,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
    document_text: str | None,
) -> None:
    fake_runtime.intent_output = RouteDecision(intent=balance_intent)
    request = sample_request.model_copy(update={"document_text": document_text})

    result = await fetch_runner.run(request, emit=emitted_events.append)

    assert isinstance(result, DirectAnswerResult)
    assert result.reason is DirectAnswerReason.MISSING_DOCUMENT
    assert [call[0] for call in fake_runtime.calls] == ["intent"]
    record = await _stored_record(run_store, emitted_events)
    assert record.intent is None
    assert record.selected_skill_id is None
    assert record.extraction_stage is None
    assert all(
        event.event_type not in {"intent.completed", "skill.selected"}
        for event in record.events
    )
    assert any(
        event.event_type == "direct_answer.completed" for event in record.events
    )
    completed = record.events[-1]
    assert completed.event_type == "run.completed"
    assert completed.usage_delta == record.usage
    assert completed.data is not None
    assert completed.data.run_count == 1
    assert completed.data.model_request_count == record.usage.requests == 2
    assert completed.data.result == result


async def test_runner_rejects_model_unsupported_material_response(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.intent_output = RespondDecision.model_construct(
        response=DirectAnswerResult(
            reason=DirectAnswerReason.UNSUPPORTED_MATERIAL,
            answer="模型越权回复",
        )
    )

    with pytest.raises(IntentRunFailedError):
        await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert [call[0] for call in fake_runtime.calls] == ["intent"]
    record = await _stored_record(run_store, emitted_events)
    assert record.status == "failed"
    assert record.intent is None
    assert record.selected_skill_id is None
    assert all(
        event.event_type != "direct_answer.completed" for event in record.events
    )
    failed = record.events[-1]
    assert failed.event_type == "run.failed"
    assert failed.error is not None
    assert failed.error.code == "intent_run_failed"
    assert failed.usage_delta == record.usage
    assert failed.data is not None
    assert failed.data.run_count == 1
    assert failed.data.model_request_count == record.usage.requests == 2


async def test_unsupported_type_returns_direct_answer_without_second_run(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    invoice_intent: IntentResult,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.intent_output = RouteDecision(intent=invoice_intent)

    result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert isinstance(result, DirectAnswerResult)
    assert result.reason is DirectAnswerReason.UNSUPPORTED_MATERIAL
    assert result.detected_document_type is MaterialType.VALUE_ADDED_INVOICE
    assert [call[0] for call in fake_runtime.calls] == ["intent"]
    record = await _stored_record(run_store, emitted_events)
    assert record.status == "completed"
    assert record.error is None
    assert record.events[-1].event_type == "run.completed"
    assert record.events[-1].data is not None
    assert record.events[-1].data.run_count == 1
    assert record.events[-1].data.model_request_count == record.usage.requests == 2
    direct_event = next(
        event for event in record.events if event.event_type == "direct_answer.completed"
    )
    assert direct_event.data is None or direct_event.data.result is None


async def test_generic_json_output_is_returned_without_business_rewriting(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    unbalanced_result: dict[str, Any],
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.extraction_output = unbalanced_result

    result = await fetch_runner.run(sample_request, emit=AsyncMock())

    assert result == unbalanced_result


async def test_stage_messages_match_public_contract(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    emitted_events: list[RunEvent],
) -> None:
    await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert [event.message for event in emitted_events if event.message] == [
        "正在执行意图识别",
        "已加载 document-type-routing",
        "已识别 Balance_Sheet",
        "正在加载 balance-sheet-extraction",
        "已加载 balance-sheet-extraction",
        "正在执行结构化提取",
        "处理完成",
    ]
    started = emitted_events[0]
    completed = emitted_events[-1]
    assert started.event_type == "run.started"
    assert started.data is not None
    assert started.data.trace_available is True
    assert started.data.run_count is None
    selected = next(
        event for event in emitted_events if event.event_type == "skill.selected"
    )
    assert selected.data is not None
    assert selected.data.run_count is None
    assert completed.event_type == "run.completed"
    assert completed.data is not None
    assert completed.data.trace_available is True
    assert completed.data.result_format == "json"


async def test_shared_usage_and_stage_deltas_equal_record_total(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert fake_runtime.usage_objects[0] is fake_runtime.usage_objects[1]
    record = await _stored_record(run_store, emitted_events)
    assert record.usage == UsageSnapshot(
        requests=4,
        input_tokens=30,
        output_tokens=15,
        total_tokens=45,
    )
    assert record.intent_stage is not None
    assert record.extraction_stage is not None
    assert record.intent_stage.usage.requests == 2
    assert record.extraction_stage.usage.requests == 2
    completed = record.events[-1]
    assert completed.event_type == "run.completed"
    assert completed.usage_delta == record.usage
    assert completed.data is not None
    assert completed.data.model_request_count == 4
    assert completed.data.run_count == 2


async def test_each_request_gets_fresh_usage_tracker(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
) -> None:
    await fetch_runner.run(sample_request, emit=AsyncMock())
    await fetch_runner.run(sample_request, emit=AsyncMock())

    assert fake_runtime.usage_objects[0] is fake_runtime.usage_objects[1]
    assert fake_runtime.usage_objects[2] is fake_runtime.usage_objects[3]
    assert fake_runtime.usage_objects[0] is not fake_runtime.usage_objects[2]


async def test_usage_above_old_token_threshold_is_observed_without_rejection(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.intent_usage = RunUsage(
        requests=2,
        input_tokens=40_000,
        output_tokens=20_000,
    )
    fake_runtime.extraction_usage = RunUsage(
        requests=2,
        input_tokens=40_000,
        output_tokens=20_000,
    )

    result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert result == _balance_sheet_result()
    completed = emitted_events[-1]
    assert completed.event_type == "run.completed"
    assert completed.usage_delta is not None
    assert completed.usage_delta.total_tokens == 120_000
    assert completed.usage_delta.output_tokens == 40_000


async def test_effective_thinking_comes_from_resolver(
    fetch_runner: FetchAgentRunner,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    thinking_resolver.effective = "provider_default"

    await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    assert thinking_resolver.calls == [ThinkingLevel.LOW]
    assert record.requested_thinking is ThinkingLevel.LOW
    assert record.effective_thinking == "provider_default"


async def test_trace_metadata_is_written_to_run_record(
    fetch_runner: FetchAgentRunner,
    trace_manager: FakeTraceManager,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    assert trace_manager.run_ids == [str(record.run_id)]
    assert record.trace_id == "1" * 32
    assert record.span_id == "2" * 16
    assert str(record.logfire_url) == f"https://trace.example/{record.run_id}"


@pytest.mark.parametrize(
    "unsafe_logfire_url",
    [
        "ftp://example.com/trace",
        "/trace/abc",
        "trace/{run_id}",
    ],
)
async def test_invalid_trace_url_is_ignored_without_failing_business_run(
    unsafe_logfire_url: str,
    fetch_runner: FetchAgentRunner,
    trace_manager: FakeTraceManager,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
    caplog: pytest.LogCaptureFixture,
) -> None:
    trace_manager.logfire_url_template = unsafe_logfire_url

    with caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"):
        result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    assert result == _balance_sheet_result()
    assert record.status == "completed"
    assert record.logfire_url is None
    assert "ValidationError" in caplog.text
    assert "ftp://example.com/trace" not in caplog.text
    assert "/trace/abc" not in caplog.text
    assert "trace/" not in caplog.text


async def test_completed_business_result_excludes_platform_metadata(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    business_result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    completed = record.events[-1]
    assert completed.data is not None
    assert completed.data.result == business_result
    assert isinstance(completed.data.result, dict)
    result_payload = completed.data.result
    forbidden = {
        "run_id",
        "conversation_id",
        "usage",
        "duration_ms",
        "model",
        "requested_thinking",
        "effective_thinking",
        "trace_id",
        "span_id",
        "logfire_url",
    }
    assert forbidden.isdisjoint(result_payload)
    assert completed.data.model == "deepseek-test"
    assert completed.data.effective_thinking == "low"


async def test_intent_failure_is_safe_and_stops_later_stages(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_runtime.intent_error = RuntimeError("SECRET prompt and payload")

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(IntentRunFailedError) as error_info,
    ):
        await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert error_info.value.code == "intent_run_failed"
    assert [call[0] for call in fake_runtime.calls] == ["intent"]
    assert "RuntimeError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await _stored_record(run_store, emitted_events)
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    assert record.events[-1].error == record.error


async def test_extraction_retry_exhaustion_is_safe(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_runtime.extraction_error = UnexpectedModelBehavior(
        "SECRET model output after retries"
    )

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(ExtractionRunFailedError) as error_info,
    ):
        await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert error_info.value.code == "extraction_run_failed"
    assert [call[0] for call in fake_runtime.calls] == ["intent", "extraction"]
    assert "UnexpectedModelBehavior" in caplog.text
    assert "SECRET" not in caplog.text
    record = await _stored_record(run_store, emitted_events)
    assert record.error is not None
    assert record.error.code == "extraction_run_failed"
    assert all(event.message != "正在校验输出" for event in record.events)
    failed = record.events[-1]
    assert failed.event_type == "run.failed"
    assert failed.usage_delta == record.usage
    assert failed.data is not None
    assert failed.data.run_count == 2
    assert failed.data.model_request_count == record.usage.requests == 2
    assert failed.data.duration_ms == record.duration_ms


async def test_cancelled_run_is_persisted_without_further_external_emit(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.extraction_error = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    assert record.events[-1].event_type == "run.failed"
    assert record.events[-1].status == "cancelled"
    assert record.events[-1].usage_delta == record.usage
    assert record.events[-1].data is not None
    assert record.events[-1].data.run_count == 2
    assert record.events[-1].data.model_request_count == record.usage.requests == 2
    assert all(event.event_type != "run.failed" for event in emitted_events)


async def test_external_disconnect_stops_all_further_emit_attempts(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    emit_calls: list[RunEvent] = []

    def disconnected_emit(event: RunEvent) -> None:
        emit_calls.append(event)
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await fetch_runner.run(sample_request, emit=disconnected_emit)

    assert len(emit_calls) == 1
    record = await run_store.get(emit_calls[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    assert record.events[-1].event_type == "run.failed"


async def test_events_are_persisted_before_external_emit(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    seen_event_ids: list[UUID] = []

    async def assert_persisted(event: RunEvent) -> None:
        stored = await run_store.get(event.run_id)
        assert stored is not None
        assert any(item.event_id == event.event_id for item in stored.events)
        seen_event_ids.append(event.event_id)

    await fetch_runner.run(sample_request, emit=assert_persisted)

    assert seen_event_ids


async def test_output_preview_is_streamed_without_persisting_high_frequency_event(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
    emitted_events: list[RunEvent],
) -> None:
    fake_runtime.emit_output_preview = True

    await fetch_runner.run(sample_request, emit=emitted_events.append)

    record = await _stored_record(run_store, emitted_events)
    assert any(event.event_type == "output.snapshot" for event in emitted_events)
    assert all(event.event_type != "output.snapshot" for event in record.events)
    assert record.events[-1].event_type == "run.completed"


async def test_prompt_contains_only_current_request_not_conversation_history(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
) -> None:
    first_request = sample_request.model_copy(
        update={"message": "上一轮中文消息", "document_text": "OLD-DOC"}
    )
    first_events: list[RunEvent] = []
    await fetch_runner.run(first_request, emit=first_events.append)
    assert first_events[0].data is not None
    first_conversation_id = first_events[0].data.conversation_id
    assert first_conversation_id is not None
    second_request = FetchRunRequest(
        conversation_id=first_conversation_id,
        message="本轮中文消息",
        document_text='{"new_document":["本轮",2]}',
        thinking_level=ThinkingLevel.LOW,
    )

    await fetch_runner.run(second_request, emit=AsyncMock())

    second_run_prompts = fake_runtime.prompts[-2:]
    assert second_run_prompts[0] == second_run_prompts[1]
    assert "本轮中文消息" in second_run_prompts[0]
    assert "OLD-DOC" not in second_run_prompts[0]
    assert json.loads(second_run_prompts[0]) == {
        "document_text": '{"new_document":["本轮",2]}',
        "message": "本轮中文消息",
    }


@pytest.mark.parametrize(
    ("document_type", "output", "expected_format"),
    (
        (
            MaterialType.BANK_STATEMENT,
            "## 模块一：单据基础信息\n\n| 字段 | 值 |\n| --- | --- |",
            "markdown",
        ),
        (MaterialType.OTHER, "返回其他材料，无法识别", "text"),
    ),
)
async def test_text_skill_output_is_returned_without_rewriting(
    document_type: MaterialType,
    output: str,
    expected_format: str,
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    emitted_events: list[RunEvent],
) -> None:
    intent = IntentResult(
        document_type=document_type,
        tags=(
            [OtherTag.FINANCIAL_INFORMATION]
            if document_type is MaterialType.OTHER
            else []
        ),
        confidence=0.8,
        reason_summary="文本材料",
    )
    fake_runtime.intent_output = RouteDecision(intent=intent)
    fake_runtime.extraction_output = output

    result = await fetch_runner.run(sample_request, emit=emitted_events.append)

    assert result == output
    assert all(event.stage != "validation" for event in emitted_events)
    completed = emitted_events[-1]
    assert completed.data is not None
    assert completed.data.result == output
    assert completed.data.result_format == expected_format

class FailCompletedEventOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False
        self.completed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            if not self.failed:
                self.failed = True
                raise OSError("SECRET store path")
        await super().append_event(run_id, event)


class AlwaysFailStartedEventStore(InMemoryRunStore):
    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.started":
            raise OSError("SECRET started event persistence")
        await super().append_event(run_id, event)


class PostCommitCompletedEventOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False
        self.completed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            await super().append_event(run_id, event)
            if not self.failed:
                self.failed = True
                raise RuntimeError("SECRET post-commit append failure")
            return
        await super().append_event(run_id, event)


class CancelPostCommitCompletedEventOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.completed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            await super().append_event(run_id, event)
            raise asyncio.CancelledError("SECRET post-commit completed cancellation")
        await super().append_event(run_id, event)


class PostCommitCompletedEventWithUnknownReconciliationStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.completed_append_attempts = 0
        self.reconciliation_failed = False

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            await super().append_event(run_id, event)
            if self.completed_append_attempts == 1:
                raise OSError("SECRET post-commit completed append")
            return
        await super().append_event(run_id, event)

    async def get(self, run_id: UUID) -> RunRecord | None:
        record = await super().get(run_id)
        if (
            record is not None
            and any(event.event_type == "run.completed" for event in record.events)
            and not self.reconciliation_failed
        ):
            self.reconciliation_failed = True
            raise OSError("SECRET reconciliation read")
        return record


class CancelPostCommitCompletedEventWithUnknownReconciliationStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.completed_append_attempts = 0
        self.reconciliation_failed = False
        self.cancellation = asyncio.CancelledError(
            "SECRET post-commit completed cancellation"
        )

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            await super().append_event(run_id, event)
            raise self.cancellation
        await super().append_event(run_id, event)

    async def get(self, run_id: UUID) -> RunRecord | None:
        record = await super().get(run_id)
        if (
            record is not None
            and any(event.event_type == "run.completed" for event in record.events)
            and not self.reconciliation_failed
        ):
            self.reconciliation_failed = True
            raise OSError("SECRET reconciliation read")
        return record


class AlwaysFailCompletedEventStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.completed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.completed":
            self.completed_append_attempts += 1
            raise OSError("SECRET persistent completed append")
        await super().append_event(run_id, event)


class FailCompletedUpdateOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    async def update(self, record: RunRecord) -> None:
        if record.status == "completed" and not self.failed:
            self.failed = True
            raise OSError("SECRET completed update")
        await super().update(record)


class AlwaysFailCompletedUpdateStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.completed_update_attempts = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == "completed":
            self.completed_update_attempts += 1
            raise OSError("SECRET persistent completed update")
        await super().update(record)


class PostCommitThenFailTerminalUpdateStore(InMemoryRunStore):
    def __init__(
        self,
        target_status: Literal["completed", "failed", "cancelled"],
    ) -> None:
        super().__init__()
        self.target_status = target_status
        self.terminal_update_attempts = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == self.target_status:
            self.terminal_update_attempts += 1
            if self.terminal_update_attempts == 1:
                await super().update(record)
                raise OSError("SECRET post-commit terminal update")
            raise OSError("SECRET terminal update retry failure")
        await super().update(record)


class CancelPostCommitTerminalUpdateStore(InMemoryRunStore):
    def __init__(
        self,
        target_status: Literal["completed", "failed"],
    ) -> None:
        super().__init__()
        self.target_status = target_status
        self.terminal_update_attempts = 0
        self.cancellation = asyncio.CancelledError(
            "SECRET post-commit terminal update cancellation"
        )

    async def update(self, record: RunRecord) -> None:
        if record.status == self.target_status:
            self.terminal_update_attempts += 1
            await super().update(record)
            raise self.cancellation
        await super().update(record)


class PostCommitTerminalUpdateWithUnknownReconciliationStore(InMemoryRunStore):
    def __init__(
        self,
        target_status: Literal["completed", "failed", "cancelled"],
    ) -> None:
        super().__init__()
        self.target_status = target_status
        self.terminal_update_attempts = 0
        self.reconciliation_reads = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == self.target_status:
            self.terminal_update_attempts += 1
            if self.terminal_update_attempts == 1:
                await super().update(record)
                raise OSError("SECRET post-commit terminal update")
            raise OSError("SECRET terminal update retry")
        await super().update(record)

    async def get(self, run_id: UUID) -> RunRecord | None:
        record = await super().get(run_id)
        if record is not None and record.status == self.target_status:
            self.reconciliation_reads += 1
            raise OSError("SECRET terminal reconciliation read")
        return record

    async def read_persisted(self, run_id: UUID) -> RunRecord | None:
        return await super().get(run_id)


class CancelFailedTerminalUpdateOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.cancelled = False

    async def update(self, record: RunRecord) -> None:
        if record.status == "failed" and not self.cancelled:
            self.cancelled = True
            raise asyncio.CancelledError()
        await super().update(record)


class CancelCancelledTerminalUpdateOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.cancelled_update_attempts = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == "cancelled":
            self.cancelled_update_attempts += 1
            if self.cancelled_update_attempts == 1:
                raise asyncio.CancelledError("store cleanup interrupted")
        await super().update(record)


class AlwaysCancelCancelledTerminalUpdateStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.cancelled_update_attempts = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == "cancelled":
            self.cancelled_update_attempts += 1
            raise asyncio.CancelledError("SECRET persistent cleanup cancellation")
        await super().update(record)


class FailFailedTerminalUpdateOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    async def update(self, record: RunRecord) -> None:
        if record.status == "failed" and not self.failed:
            self.failed = True
            raise OSError("SECRET failed terminal update")
        await super().update(record)


class FailCancelledTerminalUpdateOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.cancelled_update_attempts = 0

    async def update(self, record: RunRecord) -> None:
        if record.status == "cancelled":
            self.cancelled_update_attempts += 1
            if self.cancelled_update_attempts == 1:
                raise OSError("SECRET cancelled update")
        await super().update(record)


class FailFailedTerminalAppendOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False
        self.failed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.failed":
            self.failed_append_attempts += 1
            if not self.failed:
                self.failed = True
                raise OSError("SECRET failed terminal append")
        await super().append_event(run_id, event)


class PostCommitFailedTerminalAppendOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False
        self.failed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.failed":
            self.failed_append_attempts += 1
            await super().append_event(run_id, event)
            if not self.failed:
                self.failed = True
                raise RuntimeError("SECRET post-commit failed append")
            return
        await super().append_event(run_id, event)


class CancelPostCommitFailedTerminalAppendOnceStore(InMemoryRunStore):
    def __init__(self) -> None:
        super().__init__()
        self.failed_append_attempts = 0

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        if event.event_type == "run.failed":
            self.failed_append_attempts += 1
            await super().append_event(run_id, event)
            raise asyncio.CancelledError("SECRET post-commit failed cancellation")
        await super().append_event(run_id, event)


async def test_completed_append_precommit_failure_retries_once(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = FailCompletedEventOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    result = await runner.run(sample_request, emit=emitted.append)

    assert result == _balance_sheet_result()
    assert run_store.completed_append_attempts == 2
    run_id = emitted[0].run_id
    record = await run_store.get(run_id)
    assert record is not None
    assert record.status == "completed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert [event.event_type for event in emitted].count("run.completed") == 1


async def test_completed_append_postcommit_failure_is_reconciled(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = PostCommitCompletedEventOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    result = await runner.run(sample_request, emit=emitted.append)

    assert result == _balance_sheet_result()
    assert run_store.completed_append_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].event_type == "run.completed"
    assert [event.event_type for event in emitted].count("run.completed") == 1


async def test_completed_append_postcommit_cancellation_keeps_single_completed_terminal(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = CancelPostCommitCompletedEventOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError):
        await runner.run(sample_request, emit=emitted.append)

    assert run_store.completed_append_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_completed_append_unknown_reconciliation_does_not_retry_or_flip_terminal(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_store = PostCommitCompletedEventWithUnknownReconciliationStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(InternalError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "internal_error"
    assert run_store.completed_append_attempts == 1
    assert "OSError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_completed_append_cancelled_unknown_reconciliation_preserves_completion(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_store = CancelPostCommitCompletedEventWithUnknownReconciliationStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(asyncio.CancelledError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is run_store.cancellation
    assert run_store.completed_append_attempts == 1
    assert "OSError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_completed_append_permanent_failure_becomes_single_internal_failure(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = AlwaysFailCompletedEventStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(InternalError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "internal_error"
    assert run_store.completed_append_attempts == 2
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "internal_error"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.failed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_completed_update_failure_does_not_append_second_terminal(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = FailCompletedUpdateOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    result = await runner.run(sample_request, emit=emitted.append)

    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert result == _balance_sheet_result()
    assert record.status == "completed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert [event.event_type for event in emitted].count("run.completed") == 1


async def test_completed_update_postcommit_failure_is_reconciled_before_retry(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = PostCommitThenFailTerminalUpdateStore("completed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    result = await runner.run(sample_request, emit=emitted.append)

    assert result == _balance_sheet_result()
    assert run_store.terminal_update_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]


async def test_completed_update_postcommit_cancellation_completes_then_propagates(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = CancelPostCommitTerminalUpdateStore("completed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is run_store.cancellation
    assert run_store.terminal_update_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_completed_update_unknown_reconciliation_does_not_flip_terminal(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_store = PostCommitTerminalUpdateWithUnknownReconciliationStore("completed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(InternalError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "internal_error"
    assert run_store.terminal_update_attempts == 1
    assert run_store.reconciliation_reads == 1
    assert "OSError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.read_persisted(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert terminal_events == []


async def test_persistent_completed_update_failure_is_internal_and_not_emitted(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = AlwaysFailCompletedUpdateStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(InternalError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "internal_error"
    assert run_store.completed_update_attempts == 2
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "internal_error"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.failed"]
    assert all(event.event_type != "run.completed" for event in emitted)


async def test_cancellation_during_failure_persistence_wins_and_is_recorded(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent failed first")
    run_store = CancelFailedTerminalUpdateOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError):
        await runner.run(sample_request, emit=emitted.append)

    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    assert record.events[-1].status == "cancelled"


async def test_cancelled_terminal_update_cancellation_is_retried(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    original_cancellation = asyncio.CancelledError("original business cancellation")
    fake_runtime.intent_error = original_cancellation
    run_store = CancelCancelledTerminalUpdateOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is original_cancellation
    assert run_store.cancelled_update_attempts == 2
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "cancelled"


async def test_persistent_cancelled_store_failure_is_safe_and_never_completed(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original_cancellation = asyncio.CancelledError("original cancellation")
    fake_runtime.intent_error = original_cancellation
    run_store = AlwaysCancelCancelledTerminalUpdateStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(asyncio.CancelledError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is original_cancellation
    assert run_store.cancelled_update_attempts == 2
    assert "CancelledError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "running"
    assert record.error is None
    assert all(event.event_type not in {"run.completed", "run.failed"} for event in record.events)


async def test_failed_terminal_update_transient_failure_recovers_consistently(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = FailFailedTerminalUpdateOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "intent_run_failed"
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"


async def test_failed_terminal_update_postcommit_failure_is_reconciled_before_retry(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = PostCommitThenFailTerminalUpdateStore("failed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError):
        await runner.run(sample_request, emit=emitted.append)

    assert run_store.terminal_update_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"


async def test_failed_terminal_update_postcommit_cancellation_preserves_business_error(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = CancelPostCommitTerminalUpdateStore("failed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "intent_run_failed"
    assert run_store.terminal_update_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"


async def test_failed_terminal_update_unknown_reconciliation_preserves_failed_record(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = PostCommitTerminalUpdateWithUnknownReconciliationStore("failed")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(InternalError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value.code == "internal_error"
    assert run_store.terminal_update_attempts == 1
    assert run_store.reconciliation_reads == 1
    assert "OSError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.read_persisted(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert terminal_events == []


async def test_failed_terminal_append_precommit_failure_recovers_consistently(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = FailFailedTerminalAppendOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError):
        await runner.run(sample_request, emit=emitted.append)

    assert run_store.failed_append_attempts == 2
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"
    assert [event.event_type for event in emitted].count("run.failed") == 1


async def test_started_event_persistence_failure_does_not_count_unstarted_run(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    run_store = AlwaysFailStartedEventStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=run_store,
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(InternalError):
        await runner.run(sample_request, emit=emitted.append)

    assert fake_runtime.calls == []
    assert [event.event_type for event in emitted] == ["run.failed"]
    terminal = emitted[0]
    assert terminal.data is not None
    assert terminal.data.run_count == 0


async def test_failed_terminal_append_postcommit_failure_is_reconciled(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = PostCommitFailedTerminalAppendOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError):
        await runner.run(sample_request, emit=emitted.append)

    assert run_store.failed_append_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"
    assert [event.event_type for event in emitted].count("run.failed") == 1


async def test_failed_terminal_append_postcommit_cancellation_keeps_failed_terminal(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent model failed")
    run_store = CancelPostCommitFailedTerminalAppendOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(IntentRunFailedError):
        await runner.run(sample_request, emit=emitted.append)

    assert run_store.failed_append_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"
    assert all(event.event_type != "run.failed" for event in emitted)


async def test_cancelled_terminal_update_transient_store_failure_recovers(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    original_cancellation = asyncio.CancelledError("original cancellation")
    fake_runtime.intent_error = original_cancellation
    run_store = FailCancelledTerminalUpdateOnceStore()
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is original_cancellation
    assert run_store.cancelled_update_attempts == 2
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "cancelled"


async def test_cancelled_terminal_update_postcommit_failure_is_reconciled_before_retry(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
) -> None:
    original_cancellation = asyncio.CancelledError("original cancellation")
    fake_runtime.intent_error = original_cancellation
    run_store = PostCommitThenFailTerminalUpdateStore("cancelled")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with pytest.raises(asyncio.CancelledError) as error_info:
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is original_cancellation
    assert run_store.terminal_update_attempts == 1
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "cancelled"


async def test_cancelled_terminal_update_unknown_reconciliation_does_not_retry(
    fake_runtime: FakeRuntime,
    route_table: FetchRouteTable,
    conversation_store: InMemoryConversationStore,
    trace_manager: FakeTraceManager,
    thinking_resolver: FakeThinkingResolver,
    sample_request: FetchRunRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original_cancellation = asyncio.CancelledError("original cancellation")
    fake_runtime.intent_error = original_cancellation
    run_store = PostCommitTerminalUpdateWithUnknownReconciliationStore("cancelled")
    runner = FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, fake_runtime),
        route_table=route_table,
        conversation_store=conversation_store,
        run_store=cast(RunStore, run_store),
        trace_manager=cast(TraceManager, trace_manager),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, thinking_resolver),
    )
    emitted: list[RunEvent] = []

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(asyncio.CancelledError) as error_info,
    ):
        await runner.run(sample_request, emit=emitted.append)

    assert error_info.value is original_cancellation
    assert run_store.terminal_update_attempts == 1
    assert run_store.reconciliation_reads == 1
    assert "OSError" in caplog.text
    assert "SECRET" not in caplog.text
    record = await run_store.read_persisted(emitted[0].run_id)
    assert record is not None
    assert record.status == "cancelled"
    assert record.error is not None
    assert record.error.code == "client_disconnected"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert terminal_events == []


async def test_external_emit_failure_keeps_stable_internal_error(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    emitted_run_ids: list[UUID] = []

    def broken_emit(event: RunEvent) -> None:
        emitted_run_ids.append(event.run_id)
        raise RuntimeError("SECRET broken SSE transport")

    with pytest.raises(InternalError) as error_info:
        await fetch_runner.run(sample_request, emit=broken_emit)

    assert error_info.value.code == "internal_error"
    record = await run_store.get(emitted_run_ids[0])
    assert record is not None
    assert record.status == "failed"
    assert record.events[-1].event_type == "run.failed"
    assert record.events[-1].error is not None
    assert record.events[-1].error.code == "internal_error"
    assert record.events[-1].data is not None
    assert record.events[-1].data.run_count == 0


async def test_runtime_callback_emit_failure_is_not_model_failure(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    emitted: list[RunEvent] = []

    def fail_intent_capability(event: RunEvent) -> None:
        emitted.append(event)
        if event.event_type == "capability.loaded" and event.stage == "intent":
            raise RuntimeError("SECRET callback transport")

    with pytest.raises(InternalError) as error_info:
        await fetch_runner.run(sample_request, emit=fail_intent_capability)

    assert error_info.value.code == "internal_error"
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "internal_error"
    assert record.error.code != "intent_run_failed"


async def test_failed_terminal_emit_cancellation_preserves_failed_fact(
    fetch_runner: FetchAgentRunner,
    fake_runtime: FakeRuntime,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    fake_runtime.intent_error = RuntimeError("intent failed")
    emitted: list[RunEvent] = []

    def cancel_failed_event(event: RunEvent) -> None:
        emitted.append(event)
        if event.event_type == "run.failed":
            raise asyncio.CancelledError()

    with pytest.raises(IntentRunFailedError) as error_info:
        await fetch_runner.run(sample_request, emit=cancel_failed_event)

    assert error_info.value.code == "intent_run_failed"
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "failed"
    assert record.error is not None
    assert record.error.code == "intent_run_failed"
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert len(terminal_events) == 1
    assert terminal_events[0].status == "failed"
    assert [event.event_type for event in emitted].count("run.failed") == 1


async def test_completed_emit_failure_preserves_completed_store_terminal(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    emitted: list[RunEvent] = []

    def fail_completed(event: RunEvent) -> None:
        emitted.append(event)
        if event.event_type == "run.completed":
            raise RuntimeError("SECRET completed transport")

    with pytest.raises(InternalError) as error_info:
        await fetch_runner.run(sample_request, emit=fail_completed)

    assert error_info.value.code == "internal_error"
    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]


async def test_completed_emit_cancellation_preserves_completed_store_terminal(
    fetch_runner: FetchAgentRunner,
    sample_request: FetchRunRequest,
    run_store: InMemoryRunStore,
) -> None:
    emitted: list[RunEvent] = []

    def cancel_completed(event: RunEvent) -> None:
        emitted.append(event)
        if event.event_type == "run.completed":
            raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await fetch_runner.run(sample_request, emit=cancel_completed)

    record = await run_store.get(emitted[0].run_id)
    assert record is not None
    assert record.status == "completed"
    assert record.error is None
    terminal_events = [
        event for event in record.events if event.event_type in {"run.completed", "run.failed"}
    ]
    assert [event.event_type for event in terminal_events] == ["run.completed"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ModelNotConfiguredError(), "model_not_configured"),
        (IntentRunFailedError(), "intent_run_failed"),
        (ExtractionRunFailedError(), "extraction_run_failed"),
        (ClientDisconnectedError(), "client_disconnected"),
        (RunNotFoundError(), "run_not_found"),
        (_TestCaseNotFoundError(), "test_case_not_found"),
        (InternalError(), "internal_error"),
    ],
)
def test_app_errors_have_stable_public_contract(error: AppError, code: str) -> None:
    public = error.to_public_error()

    assert error.code == code
    assert public.code == code
    assert public.message == error.message
    assert public.stage == error.stage
    assert 400 <= error.http_status < 600
