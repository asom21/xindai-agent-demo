import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest
from pydantic_ai.exceptions import (
    ContentFilterError,
    IncompleteToolCall,
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import FinishReason
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    FetchRunRequest,
    IntentResult,
    RouteDecision,
    parse_intent_output,
)
from app.agents.fetch.runner import FetchAgentRunner, FetchRunProgress
from app.core.errors import AppError
from app.observability.tracing import TraceManager
from app.runtime.events import PublicEventData, RunEvent, UsageSnapshot
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import PydanticFetchRuntime, RuntimeRunResult
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skills import SkillRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore


@pytest.fixture
def backend_root() -> Path:
    return Path(__file__).resolve().parents[3]


class _Thinking:
    def effective_thinking(self, level: object) -> str:
        del level
        return "low"


class _FakeRuntime:
    enabled_business_skill_ids = frozenset({"balance-sheet-extraction"})

    def __init__(
        self,
        *,
        document_type: str = "Balance_Sheet",
        duplicate: bool = False,
        extraction_finish_reason: str | None = None,
    ) -> None:
        self.document_type = document_type
        self.duplicate = duplicate
        self.extraction_finish_reason = extraction_finish_reason

    async def run_intent(
        self,
        *,
        prompt: str,
        thinking_level: object,
        usage: RunUsage,
        emit: object,
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[RouteDecision]:
        del prompt, thinking_level, emit, run_id
        usage.incr(RunUsage(requests=1))
        raw_output = f'{{"document_type":"{self.document_type}","tag":""}}'
        output = RouteDecision(
            intent=IntentResult(document_type=self.document_type, tag="")
        )
        return RuntimeRunResult(
            output=output,
            usage_delta=UsageSnapshot(requests=1),
            loaded_capabilities=set(),
            model_request_count=1,
            raw_output=raw_output,
        )

    async def run_extraction(
        self,
        *,
        routing_result: str,
        document: str,
        thinking_level: object,
        usage: RunUsage,
        emit: object,
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[str]:
        assert routing_result == (
            f'{{"document_type":"{self.document_type}","tag":""}}'
        )
        del document, thinking_level
        assert run_id is not None
        emitter = cast(Callable[[RunEvent], Awaitable[None]], emit)
        usage.incr(RunUsage(requests=2, tool_calls=1))
        await emitter(
            RunEvent(
                run_id=run_id,
                event_type="capability.loaded",
                stage="extraction",
                status="completed",
                message="已加载 balance-sheet-extraction",
                data=PublicEventData(capability_id="balance-sheet-extraction"),
            )
        )
        loaded = {"balance-sheet-extraction"}
        if self.duplicate:
            await emitter(
                RunEvent(
                    run_id=run_id,
                    event_type="capability.loaded",
                    stage="extraction",
                    status="completed",
                    message="已加载 second-skill",
                    data=PublicEventData(capability_id="second-skill"),
                )
            )
            loaded.add("second-skill")
        await emitter(
            RunEvent(
                run_id=run_id,
                event_type="output.delta",
                stage="extraction",
                status="running",
                message="正在生成内容",
                data=PublicEventData(
                    result_format="text",
                    partial=True,
                    delta='{"company":"示例企业"}',
                ),
            )
        )
        return RuntimeRunResult(
            output='{"company":"示例企业"}',
            usage_delta=UsageSnapshot(requests=2, tool_calls=1),
            loaded_capabilities=loaded,
            model_request_count=2,
            finish_reason=cast(FinishReason | None, self.extraction_finish_reason),
        )


class _HttpFailingRuntime(_FakeRuntime):
    def __init__(self, *, status_code: int, failing_stage: str, body: str) -> None:
        super().__init__()
        self.status_code = status_code
        self.failing_stage = failing_stage
        self.body = body

    def _error(self) -> ModelHTTPError:
        return ModelHTTPError(
            status_code=self.status_code,
            model_name="safe-test-model",
            body=self.body,
            headers={
                "retry-after": "7",
                "authorization": "Bearer AUTH-HEADER-SECRET",
            },
        )

    async def run_intent(self, **kwargs: object) -> RuntimeRunResult[RouteDecision]:
        if self.failing_stage == "intent":
            raise self._error()
        return await super().run_intent(**kwargs)  # pyright: ignore[reportArgumentType]

    async def run_extraction(self, **kwargs: object) -> RuntimeRunResult[str]:
        if self.failing_stage == "extraction":
            raise self._error()
        return await super().run_extraction(**kwargs)  # pyright: ignore[reportArgumentType]


class _IntentOutputFailingRuntime(_FakeRuntime):
    def __init__(self, raw_output: str) -> None:
        super().__init__()
        self.raw_output = raw_output

    async def run_intent(self, **kwargs: object) -> RuntimeRunResult[RouteDecision]:
        usage = cast(RunUsage, kwargs["usage"])
        usage.incr(RunUsage(requests=1))
        output = parse_intent_output(self.raw_output)
        return RuntimeRunResult(
            output=output,
            usage_delta=UsageSnapshot(requests=1),
            loaded_capabilities=set(),
            model_request_count=1,
            raw_output=self.raw_output,
        )


class _ModelFailingRuntime(_FakeRuntime):
    def __init__(self, *, failing_stage: str, error: Exception) -> None:
        super().__init__()
        self.failing_stage = failing_stage
        self.error = error

    async def run_intent(self, **kwargs: object) -> RuntimeRunResult[RouteDecision]:
        if self.failing_stage == "intent":
            raise self.error
        return await super().run_intent(**kwargs)  # pyright: ignore[reportArgumentType]

    async def run_extraction(self, **kwargs: object) -> RuntimeRunResult[str]:
        if self.failing_stage == "extraction":
            raise self.error
        return await super().run_extraction(**kwargs)  # pyright: ignore[reportArgumentType]


def _content_filter_error(secret: str) -> Exception:
    return ContentFilterError("filtered", body=secret)


def _incomplete_tool_call_error(secret: str) -> Exception:
    return IncompleteToolCall("incomplete", body=secret)


def _unexpected_model_behavior(secret: str) -> Exception:
    return UnexpectedModelBehavior("invalid", body=secret)


def _model_api_error(secret: str) -> Exception:
    return ModelAPIError("safe-test-model", secret)


def _runner(runtime: _FakeRuntime, backend_root: Path) -> FetchAgentRunner:
    registry = SkillRegistry(backend_root / "skills" / "fetch")
    return FetchAgentRunner(
        runtime=cast(PydanticFetchRuntime, runtime),
        runtime_registry=SkillRuntimeRegistry(backend_root / "skills" / "fetch", registry),
        conversation_store=InMemoryConversationStore(),
        run_store=InMemoryRunStore(),
        trace_manager=TraceManager(None, None, enabled=False),
        model_name="test-model",
        thinking_resolver=cast(ModelRuntime, _Thinking()),
    )


@pytest.mark.asyncio
async def test_chat_classified_as_other_still_runs_run2(backend_root: Path) -> None:
    events: list[RunEvent] = []
    progress = FetchRunProgress()

    result = await _runner(_FakeRuntime(document_type="other"), backend_root).run(
        FetchRunRequest(message="你好"),
        emit=events.append,
        progress=progress,
    )

    assert result == '{"company":"示例企业"}'
    assert progress.run_count == 2
    assert progress.usage.requests == 3
    assert not any(event.event_type == "direct_answer.completed" for event in events)
    assert events[-1].data is not None
    assert events[-1].data.result_format == "text"


@pytest.mark.asyncio
async def test_route_runs_generic_run2_and_returns_raw_string(backend_root: Path) -> None:
    events: list[RunEvent] = []
    progress = FetchRunProgress()

    result = await _runner(_FakeRuntime(), backend_root).run(
        FetchRunRequest(message="资产负债表OCR"),
        emit=events.append,
        progress=progress,
    )

    assert result == '{"company":"示例企业"}'
    assert progress.run_count == 2
    assert progress.usage.requests == 3
    completed = events[-1]
    assert completed.event_type == "run.completed"
    assert completed.data is not None
    assert completed.data.result_format == "text"
    assert completed.data.result == result
    decision = next(event for event in events if event.event_type == "decision.completed")
    assert decision.data is not None
    assert decision.data.decision is not None
    assert "selected_skill_id" not in decision.data.decision.model_dump()


@pytest.mark.parametrize(
    ("raw_output", "expected_code"),
    [
        ("", "intent_output_empty"),
        ("not json", "intent_output_invalid_json"),
        (
            '```json\n{"document_type":"other","tag":""}\n```',
            "intent_output_invalid_json",
        ),
        ('{"document_type":"other"}', "intent_output_contract_mismatch"),
    ],
)
@pytest.mark.asyncio
async def test_run1_output_failures_use_stable_public_codes(
    backend_root: Path,
    raw_output: str,
    expected_code: str,
) -> None:
    events: list[RunEvent] = []

    with pytest.raises(AppError) as caught:
        await _runner(_IntentOutputFailingRuntime(raw_output), backend_root).run(
            FetchRunRequest(message="待分类材料"),
            emit=events.append,
        )

    assert caught.value.code == expected_code
    assert caught.value.stage == "intent"
    assert events[-1].event_type == "run.failed"
    assert events[-1].error is not None
    assert events[-1].error.code == expected_code


@pytest.mark.asyncio
async def test_run2_length_finish_reason_returns_success_with_warning(
    backend_root: Path,
) -> None:
    events: list[RunEvent] = []

    result = await _runner(
        _FakeRuntime(extraction_finish_reason="length"),
        backend_root,
    ).run(
        FetchRunRequest(message="资产负债表OCR"),
        emit=events.append,
    )

    assert result == '{"company":"示例企业"}'
    completed = events[-1]
    assert completed.event_type == "run.completed"
    assert completed.data is not None
    assert [warning.model_dump() for warning in completed.data.warnings or []] == [
        {
            "code": "model_output_truncated",
            "message": "模型输出达到长度上限，结果可能不完整",
            "stage": "extraction",
        }
    ]


@pytest.mark.asyncio
async def test_loading_multiple_business_skills_fails_run2(backend_root: Path) -> None:
    events: list[RunEvent] = []

    async def capture(event: RunEvent) -> None:
        events.append(event)

    with pytest.raises(AppError) as error:
        await _runner(_FakeRuntime(duplicate=True), backend_root).run(
            FetchRunRequest(message="资产负债表OCR"),
            emit=capture,
        )

    assert error.value.code == "skill_selection_failed"
    assert error.value.stage == "router"
    assert events[-1].event_type == "run.failed"
    assert events[-1].error is not None
    assert events[-1].error.code == "skill_selection_failed"


@pytest.mark.parametrize(
    ("status_code", "expected_code", "expected_message"),
    [
        (401, "model_service_auth_failed", "模型服务鉴权失败"),
        (403, "model_service_auth_failed", "模型服务鉴权失败"),
        (408, "model_request_timeout", "模型请求超时"),
        (504, "model_request_timeout", "模型请求超时"),
        (429, "model_rate_limited", "模型服务请求过于频繁"),
        (500, "model_service_unavailable", "模型服务暂时不可用"),
        (599, "model_service_unavailable", "模型服务暂时不可用"),
        (400, "model_request_rejected", "模型服务拒绝了请求"),
        (499, "model_request_rejected", "模型服务拒绝了请求"),
    ],
)
@pytest.mark.parametrize("failing_stage", ["intent", "extraction"])
async def test_model_http_errors_are_classified_and_logged_safely(
    backend_root: Path,
    caplog: pytest.LogCaptureFixture,
    status_code: int,
    expected_code: str,
    expected_message: str,
    failing_stage: str,
) -> None:
    body_secret = "MODEL-RESPONSE-BODY-SECRET"
    document_secret = "DOCUMENT-BODY-SECRET"
    events: list[RunEvent] = []
    runtime = _HttpFailingRuntime(
        status_code=status_code,
        failing_stage=failing_stage,
        body=body_secret,
    )

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(AppError) as caught,
    ):
        await _runner(runtime, backend_root).run(
            FetchRunRequest(message=document_secret),
            emit=events.append,
        )

    error = caught.value
    assert error.code == expected_code
    assert error.message == expected_message
    assert error.stage == failing_stage
    assert events[-1].event_type == "run.failed"
    assert events[-1].error is not None
    assert events[-1].error.code == expected_code
    assert events[-1].error.stage == failing_stage
    assert f"stage={failing_stage}" in caplog.text
    assert "model=safe-test-model" in caplog.text
    assert f"status_code={status_code}" in caplog.text
    assert "retry_after=7" in caplog.text
    assert body_secret not in caplog.text
    assert document_secret not in caplog.text
    assert "AUTH-HEADER-SECRET" not in caplog.text


@pytest.mark.parametrize(
    ("error_factory", "expected_code"),
    [
        (
            _content_filter_error,
            "model_content_filtered",
        ),
        (
            _incomplete_tool_call_error,
            "model_tool_call_incomplete",
        ),
        (
            _unexpected_model_behavior,
            "model_response_invalid",
        ),
        (
            _model_api_error,
            "model_request_failed",
        ),
    ],
)
@pytest.mark.parametrize("failing_stage", ["intent", "extraction"])
@pytest.mark.asyncio
async def test_non_http_model_errors_are_classified_and_logged_safely(
    backend_root: Path,
    caplog: pytest.LogCaptureFixture,
    error_factory: Callable[[str], Exception],
    expected_code: str,
    failing_stage: str,
) -> None:
    response_secret = "PRIVATE-MODEL-RESPONSE"
    document_secret = "PRIVATE-DOCUMENT"
    events: list[RunEvent] = []
    runtime = _ModelFailingRuntime(
        failing_stage=failing_stage,
        error=error_factory(response_secret),
    )

    with (
        caplog.at_level(logging.ERROR, logger="app.agents.fetch.runner"),
        pytest.raises(AppError) as caught,
    ):
        await _runner(runtime, backend_root).run(
            FetchRunRequest(message=document_secret),
            emit=events.append,
        )

    assert caught.value.code == expected_code
    assert caught.value.stage == failing_stage
    assert events[-1].error is not None
    assert events[-1].error.code == expected_code
    assert f"stage={failing_stage}" in caplog.text
    assert f"error_category={expected_code}" in caplog.text
    assert response_secret not in caplog.text
    assert document_secret not in caplog.text
