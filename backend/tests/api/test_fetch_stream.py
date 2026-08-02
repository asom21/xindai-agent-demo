from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine
from contextlib import suppress
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.usage import RunUsage
from pytest import MonkeyPatch

from app.agents.fetch.models import (
    DirectAnswerReason,
    DirectAnswerResult,
    FetchResult,
    FetchRunRequest,
)
from app.agents.fetch.runner import FetchAgentRunner, FetchRunProgress
from app.api.routes import stream_fetch_run
from app.core.errors import (
    AppError,
    IntentRunFailedError,
    ModelNotConfiguredError,
)
from app.core.services import AppServices
from app.main import create_app
from app.runtime.events import PublicEventData, RunEvent, UsageSnapshot


def _direct_result() -> DirectAnswerResult:
    return DirectAnswerResult(
        reason=DirectAnswerReason.CHAT,
        answer="测试回复",
    )


def _completed_event(run_id: UUID) -> RunEvent:
    return RunEvent(
        run_id=run_id,
        event_type="run.completed",
        stage="run",
        status="completed",
        message="完成",
        usage_delta=UsageSnapshot(),
        data=PublicEventData(
            model_request_count=0,
            run_count=0,
            duration_ms=0,
            result_format="text",
            result=_direct_result(),
        ),
    )


class FakeRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del progress
        run_id = uuid4()
        for event in (
            RunEvent(
                run_id=run_id,
                event_type="run.started",
                stage="run",
                status="running",
                message="开始",
            ),
            _completed_event(run_id),
        ):
            emitted = emit(event)
            if emitted is not None:
                await emitted
        return cast(FetchResult, object())


def _event_names(payload: str) -> list[str]:
    return [
        line.removeprefix("event: ")
        for line in payload.splitlines()
        if line.startswith("event: ")
    ]


def _event_payload(frame: str) -> dict[str, object]:
    data_line = next(line for line in frame.splitlines() if line.startswith("data: "))
    return cast(dict[str, object], json.loads(data_line.removeprefix("data: ")))


async def _next_event_frame(stream: AsyncGenerator[str]) -> str:
    async for frame in stream:
        if not frame.startswith(":"):
            return frame
    raise StopAsyncIteration


def _assert_zero_fallback_metrics(payload: dict[str, object]) -> None:
    usage = cast(dict[str, object], payload["usage_delta"])
    assert usage == {
        "requests": 0,
        "tool_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "total_tokens": 0,
    }
    data = cast(dict[str, object], payload["data"])
    assert data["run_count"] == 0
    assert data["model_request_count"] == 0
    assert isinstance(data["duration_ms"], int | float)
    assert data["duration_ms"] >= 0


def test_post_run_streams_started_then_completed(
    services_factory: Callable[..., AppServices],
) -> None:
    services = services_factory(fetch_runner=cast(FetchAgentRunner, FakeRunner()))
    client = TestClient(create_app(services=services))

    response = client.post(
        "/api/agents/fetch/runs",
        json={"message": "提取", "document_text": "有效材料", "thinking_level": "low"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache, no-transform"
    assert response.headers["x-accel-buffering"] == "no"
    assert response.headers["connection"] == "keep-alive"
    assert response.text.startswith(": keep-alive\n\n")
    assert _event_names(response.text) == ["run.started", "run.completed"]


def test_sse_does_not_echo_request_secrets(
    services_factory: Callable[..., AppServices],
) -> None:
    secret = "PROMPT-PAYLOAD-API-KEY-SECRET"
    services = services_factory(fetch_runner=cast(FetchAgentRunner, FakeRunner()))
    response = TestClient(create_app(services=services)).post(
        "/api/agents/fetch/runs",
        json={
            "message": secret,
            "document_text": secret,
            "thinking_level": "low",
        },
    )

    assert response.status_code == 200
    assert secret not in response.text


class CancelAwareRunner:
    def __init__(self) -> None:
        self.cancelled = asyncio.Event()
        self.release = asyncio.Event()

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request, progress
        run_id = uuid4()
        emitted = emit(
            RunEvent(
                run_id=run_id,
                event_type="run.started",
                stage="run",
                status="running",
                message="开始",
            )
        )
        if emitted is not None:
            await emitted
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        raise AssertionError("runner continued after the stream was closed")


async def test_stream_close_cancels_and_awaits_runner() -> None:
    runner = CancelAwareRunner()
    request = FetchRunRequest(message="提取", document_text="有效材料")
    stream = stream_fetch_run(
        cast(FetchAgentRunner, runner),
        request,
        heartbeat_interval_ms=10,
    )

    heartbeat = await anext(stream)
    first = await anext(stream)
    await stream.aclose()

    assert heartbeat == ": keep-alive\n\n"
    assert "event: run.started" in first
    await asyncio.wait_for(runner.cancelled.wait(), timeout=1)


async def test_idle_stream_emits_comment_heartbeat(
) -> None:
    runner = CancelAwareRunner()
    request = FetchRunRequest(message="提取")
    stream = stream_fetch_run(
        cast(FetchAgentRunner, runner),
        request,
        heartbeat_interval_ms=10,
    )

    immediate_heartbeat = await anext(stream)
    first = await anext(stream)
    idle_heartbeat = await asyncio.wait_for(anext(stream), timeout=0.2)
    await stream.aclose()

    assert immediate_heartbeat == ": keep-alive\n\n"
    assert "event: run.started" in first
    assert idle_heartbeat == ": keep-alive\n\n"
    await asyncio.wait_for(runner.cancelled.wait(), timeout=1)


async def test_consumer_cancellation_retrieves_all_internal_tasks(
    monkeypatch: MonkeyPatch,
) -> None:
    runner = CancelAwareRunner()
    request = FetchRunRequest(message="提取", document_text="有效材料")
    created_tasks: list[asyncio.Task[object]] = []
    original_create_task = asyncio.create_task

    def track_task(coroutine: Coroutine[Any, Any, object]) -> asyncio.Task[object]:
        task = original_create_task(coroutine)
        created_tasks.append(task)
        return task

    monkeypatch.setattr("app.api.routes.asyncio.create_task", track_task)
    stream = stream_fetch_run(
        cast(FetchAgentRunner, runner),
        request,
        heartbeat_interval_ms=10,
    )
    first = await _next_event_frame(stream)
    pending_read = original_create_task(anext(stream))
    await asyncio.sleep(0)

    pending_read.cancel()
    with pytest.raises(asyncio.CancelledError):
        await pending_read
    await asyncio.wait_for(runner.cancelled.wait(), timeout=1)
    await asyncio.sleep(0)

    assert "event: run.started" in first
    assert created_tasks
    assert all(task.done() for task in created_tasks)


class FailedThenRaisesRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request, progress
        error = IntentRunFailedError()
        emitted = emit(
            RunEvent(
                run_id=uuid4(),
                event_type="run.failed",
                stage="run",
                status="failed",
                message=error.message,
                error=error.to_public_error(),
                usage_delta=UsageSnapshot(),
                data=PublicEventData(
                    model_request_count=0,
                    run_count=0,
                    duration_ms=0,
                ),
            )
        )
        if emitted is not None:
            await emitted
        raise error


async def test_failed_event_then_app_error_is_retrieved_by_stream_task() -> None:
    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, object]] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unhandled.append(dict(context)))
    try:
        stream = stream_fetch_run(
            cast(FetchAgentRunner, FailedThenRaisesRunner()),
            FetchRunRequest(message="提取", document_text="有效材料"),
            heartbeat_interval_ms=10,
        )
        frames = [frame async for frame in stream if not frame.startswith(":")]
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert len(frames) == 1
    assert "event: run.failed" in frames[0]
    payload = _event_payload(frames[0])
    assert cast(dict[str, object], payload["error"])["code"] == "intent_run_failed"
    assert unhandled == []


class RaisesBeforeTerminalRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request, emit, progress
        raise RuntimeError("SECRET prompt and API key")


class ReturnsWithoutTerminalRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request, emit, progress
        return cast(FetchResult, object())


class DirectAppErrorRunner:
    def __init__(self, error: AppError) -> None:
        self.error = error

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request, emit, progress
        raise self.error


class SelfCancellingRunner:
    def __init__(
        self,
        events: tuple[RunEvent, ...] = (),
        *,
        progress_usage: RunUsage | None = None,
        run_count: int = 0,
    ) -> None:
        self.events = events
        self.progress_usage = progress_usage
        self.run_count = run_count

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        del request
        assert progress is not None
        if self.progress_usage is not None:
            progress.usage.incr(self.progress_usage)
        progress.run_count = self.run_count
        for event in self.events:
            emitted = emit(event)
            if emitted is not None:
                await emitted
        current_task = asyncio.current_task()
        assert current_task is not None
        current_task.cancel()
        await asyncio.sleep(0)
        raise AssertionError("self-cancelled runner continued")


async def test_runner_exception_before_terminal_emits_safe_internal_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, RaisesBeforeTerminalRunner()),
        FetchRunRequest(message="PROMPT-SECRET", document_text="PAYLOAD-SECRET"),
        heartbeat_interval_ms=10,
    )

    with caplog.at_level(logging.WARNING, logger="app.api.routes"):
        frame = await asyncio.wait_for(_next_event_frame(stream), timeout=1)
        with suppress(StopAsyncIteration):
            await anext(stream)

    payload = _event_payload(frame)
    assert "event: run.failed" in frame
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"
    assert cast(dict[str, object], payload["data"])["trace_available"] is False
    assert payload["run_id"] != payload["event_id"]
    _assert_zero_fallback_metrics(payload)
    assert "SECRET" not in frame
    assert "SECRET" not in caplog.text
    assert caplog.text.count("RuntimeError") == 1


async def test_runner_return_without_terminal_does_not_hang() -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, ReturnsWithoutTerminalRunner()),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    frame = await asyncio.wait_for(_next_event_frame(stream), timeout=1)
    with suppress(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), timeout=1)

    payload = _event_payload(frame)
    assert "event: run.failed" in frame
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"
    _assert_zero_fallback_metrics(payload)


@pytest.mark.parametrize(
    "runner_error",
    [
        ModelNotConfiguredError(),
        AppError(
            code="runner_specific_error",
            message="SECRET runner cause and payload",
            http_status=418,
            stage="intent",
        ),
    ],
    ids=["model-not-configured", "other-app-error"],
)
async def test_direct_app_error_without_terminal_is_always_internal(
    runner_error: AppError,
) -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, DirectAppErrorRunner(runner_error)),
        FetchRunRequest(message="PROMPT-SECRET", document_text="PAYLOAD-SECRET"),
        heartbeat_interval_ms=10,
    )

    frame = await asyncio.wait_for(_next_event_frame(stream), timeout=1)
    with suppress(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), timeout=1)

    payload = _event_payload(frame)
    public_error = cast(dict[str, object], payload["error"])
    assert "event: run.failed" in frame
    assert public_error == {
        "code": "internal_error",
        "message": "处理失败，请稍后重试",
        "stage": "run",
    }
    assert runner_error.code not in frame
    assert "SECRET" not in frame


async def _collect_stream_frames(stream: AsyncGenerator[str]) -> list[str]:
    return [frame async for frame in stream if not frame.startswith(":")]


async def test_runner_self_cancel_without_events_emits_internal_terminal() -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, SelfCancellingRunner()),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [_event_names(frame) for frame in frames] == [["run.failed"]]
    payload = _event_payload(frames[0])
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"
    _assert_zero_fallback_metrics(payload)


async def test_runner_self_cancel_after_nonterminal_adds_one_internal_terminal() -> None:
    run_id = uuid4()
    started = RunEvent(
        run_id=run_id,
        event_type="run.started",
        stage="run",
        status="running",
        message="开始",
        data=PublicEventData(trace_available=True),
    )
    stream = stream_fetch_run(
        cast(FetchAgentRunner, SelfCancellingRunner((started,))),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [name for frame in frames for name in _event_names(frame)] == [
        "run.started",
        "run.failed",
    ]
    terminal = _event_payload(frames[-1])
    assert terminal["run_id"] == str(run_id)
    assert cast(dict[str, object], terminal["data"])["trace_available"] is True
    assert cast(dict[str, object], terminal["error"])["code"] == "internal_error"
    _assert_zero_fallback_metrics(terminal)


async def test_stream_drops_duplicate_and_cross_run_events(
    caplog: pytest.LogCaptureFixture,
) -> None:
    run_id = uuid4()
    started = RunEvent(
        run_id=run_id,
        event_type="run.started",
        stage="run",
        status="running",
        message="开始",
        data=PublicEventData(trace_available=True),
    )
    local_stage = RunEvent(
        run_id=run_id,
        event_type="stage.started",
        stage="intent",
        status="running",
        message="本地阶段",
    )
    foreign_stage = RunEvent(
        run_id=uuid4(),
        event_type="stage.started",
        stage="intent",
        status="running",
        message="SECRET foreign payload",
    )
    stream = stream_fetch_run(
        cast(
            FetchAgentRunner,
            SelfCancellingRunner((started, started, foreign_stage, local_stage)),
        ),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    with caplog.at_level(logging.WARNING, logger="app.api.routes"):
        frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [name for frame in frames for name in _event_names(frame)] == [
        "run.started",
        "stage.started",
        "run.failed",
    ]
    assert {payload["run_id"] for payload in map(_event_payload, frames)} == {
        str(run_id)
    }
    public_text = "".join(frames) + caplog.text
    assert "SECRET" not in public_text
    assert "_DuplicateRunEventError" in caplog.text
    assert "_CrossRunEventError" in caplog.text


async def test_fallback_terminal_uses_shared_progress_authoritative_snapshot() -> None:
    run_id = uuid4()
    events = (
        RunEvent(
            run_id=run_id,
            event_type="run.started",
            stage="run",
            status="running",
            message="开始",
            data=PublicEventData(trace_available=True, run_count=1),
        ),
        RunEvent(
            run_id=run_id,
            event_type="model.request.completed",
            stage="intent",
            status="completed",
            message="模型请求已完成",
            usage_delta=UsageSnapshot(
                requests=1,
                tool_calls=1,
                input_tokens=100,
                output_tokens=20,
                cache_read_tokens=10,
                cache_write_tokens=5,
                total_tokens=120,
            ),
            data=PublicEventData(model_request_count=1),
        ),
        RunEvent(
            run_id=run_id,
            event_type="skill.selected",
            stage="router",
            status="completed",
            message="正在加载 balance-sheet-extraction",
            data=PublicEventData(
                skill_id="balance-sheet-extraction",
                run_count=2,
            ),
        ),
        RunEvent(
            run_id=run_id,
            event_type="model.request.completed",
            stage="extraction",
            status="completed",
            message="模型请求已完成",
            usage_delta=UsageSnapshot(
                requests=1,
                input_tokens=200,
                output_tokens=50,
                cache_read_tokens=20,
                cache_write_tokens=15,
                total_tokens=250,
            ),
            # Runtime request counters are scoped to one agent.run(), so Run2 resets.
            data=PublicEventData(model_request_count=1),
        ),
    )
    stream = stream_fetch_run(
        cast(
            FetchAgentRunner,
            SelfCancellingRunner(
                events,
                progress_usage=RunUsage(
                    requests=3,
                    tool_calls=2,
                    input_tokens=333,
                    output_tokens=77,
                    cache_read_tokens=40,
                    cache_write_tokens=20,
                ),
                run_count=2,
            ),
        ),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    terminal = _event_payload(frames[-1])
    assert cast(dict[str, object], terminal["usage_delta"]) == {
        "requests": 3,
        "tool_calls": 2,
        "input_tokens": 333,
        "output_tokens": 77,
        "cache_read_tokens": 40,
        "cache_write_tokens": 20,
        "total_tokens": 410,
    }
    data = cast(dict[str, object], terminal["data"])
    assert data["run_count"] == 2
    assert data["model_request_count"] == 3
    assert data["trace_available"] is True
    assert isinstance(data["duration_ms"], int | float)
    assert data["duration_ms"] >= 0


async def test_runner_self_cancel_after_queued_terminal_does_not_add_failure() -> None:
    completed = _completed_event(uuid4())
    stream = stream_fetch_run(
        cast(FetchAgentRunner, SelfCancellingRunner((completed,))),
        FetchRunRequest(message="提取", document_text="有效材料"),
        heartbeat_interval_ms=10,
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [name for frame in frames for name in _event_names(frame)] == [
        "run.completed"
    ]
