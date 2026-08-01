from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine
from contextlib import suppress
from typing import Any, cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.agents.fetch.models import FetchBusinessResult, FetchRunRequest
from app.agents.fetch.runner import FetchAgentRunner
from app.api.routes import stream_fetch_run
from app.core.errors import (
    AppError,
    IntentRunFailedError,
    ModelNotConfiguredError,
)
from app.core.services import AppServices
from app.main import create_app
from app.runtime.events import PublicEventData, RunEvent


class FakeRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
    ) -> FetchBusinessResult:
        run_id = uuid4()
        for event in (
            RunEvent(
                run_id=run_id,
                event_type="run.started",
                stage="run",
                status="running",
                message="开始",
            ),
            RunEvent(
                run_id=run_id,
                event_type="run.completed",
                stage="run",
                status="completed",
                message="完成",
            ),
        ):
            emitted = emit(event)
            if emitted is not None:
                await emitted
        return cast(FetchBusinessResult, object())


def _event_names(payload: str) -> list[str]:
    return [
        line.removeprefix("event: ")
        for line in payload.splitlines()
        if line.startswith("event: ")
    ]


def _event_payload(frame: str) -> dict[str, object]:
    data_line = next(line for line in frame.splitlines() if line.startswith("data: "))
    return cast(dict[str, object], json.loads(data_line.removeprefix("data: ")))


def test_post_run_streams_started_then_completed(
    services_factory: Callable[..., AppServices],
) -> None:
    services = services_factory(fetch_runner=cast(FetchAgentRunner, FakeRunner()))
    client = TestClient(create_app(services=services))

    response = client.post(
        "/api/agents/fetch/runs",
        json={"message": "提取", "document_payload": [], "thinking_level": "medium"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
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
            "document_payload": [{"raw": secret}],
            "thinking_level": "medium",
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
    ) -> FetchBusinessResult:
        del request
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
    request = FetchRunRequest(message="提取", document_payload=[])
    stream = stream_fetch_run(cast(FetchAgentRunner, runner), request)

    first = await anext(stream)
    await stream.aclose()

    assert "event: run.started" in first
    await asyncio.wait_for(runner.cancelled.wait(), timeout=1)


async def test_consumer_cancellation_retrieves_all_internal_tasks(
    monkeypatch: MonkeyPatch,
) -> None:
    runner = CancelAwareRunner()
    request = FetchRunRequest(message="提取", document_payload=[])
    created_tasks: list[asyncio.Task[object]] = []
    original_create_task = asyncio.create_task

    def track_task(coroutine: Coroutine[Any, Any, object]) -> asyncio.Task[object]:
        task = original_create_task(coroutine)
        created_tasks.append(task)
        return task

    monkeypatch.setattr("app.api.routes.asyncio.create_task", track_task)
    stream = stream_fetch_run(cast(FetchAgentRunner, runner), request)
    first = await anext(stream)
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
    ) -> FetchBusinessResult:
        del request
        error = IntentRunFailedError()
        emitted = emit(
            RunEvent(
                run_id=uuid4(),
                event_type="run.failed",
                stage="run",
                status="failed",
                message=error.message,
                error=error.to_public_error(),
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
            FetchRunRequest(message="提取", document_payload=[]),
        )
        frames = [frame async for frame in stream]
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
    ) -> FetchBusinessResult:
        del request, emit
        raise RuntimeError("SECRET prompt and API key")


class ReturnsWithoutTerminalRunner:
    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
    ) -> FetchBusinessResult:
        del request, emit
        return cast(FetchBusinessResult, object())


class DirectAppErrorRunner:
    def __init__(self, error: AppError) -> None:
        self.error = error

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
    ) -> FetchBusinessResult:
        del request, emit
        raise self.error


class SelfCancellingRunner:
    def __init__(self, events: tuple[RunEvent, ...] = ()) -> None:
        self.events = events

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: Callable[[RunEvent], Awaitable[None] | None],
    ) -> FetchBusinessResult:
        del request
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
        FetchRunRequest(message="PROMPT-SECRET", document_payload=["PAYLOAD-SECRET"]),
    )

    with caplog.at_level(logging.WARNING, logger="app.api.routes"):
        frame = await asyncio.wait_for(anext(stream), timeout=1)
        with suppress(StopAsyncIteration):
            await anext(stream)

    payload = _event_payload(frame)
    assert "event: run.failed" in frame
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"
    assert cast(dict[str, object], payload["data"])["trace_available"] is False
    assert payload["run_id"] != payload["event_id"]
    assert "SECRET" not in frame
    assert "SECRET" not in caplog.text
    assert caplog.text.count("RuntimeError") == 1


async def test_runner_return_without_terminal_does_not_hang() -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, ReturnsWithoutTerminalRunner()),
        FetchRunRequest(message="提取", document_payload=[]),
    )

    frame = await asyncio.wait_for(anext(stream), timeout=1)
    with suppress(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), timeout=1)

    payload = _event_payload(frame)
    assert "event: run.failed" in frame
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"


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
        FetchRunRequest(message="PROMPT-SECRET", document_payload=["PAYLOAD-SECRET"]),
    )

    frame = await asyncio.wait_for(anext(stream), timeout=1)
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
    return [frame async for frame in stream]


async def test_runner_self_cancel_without_events_emits_internal_terminal() -> None:
    stream = stream_fetch_run(
        cast(FetchAgentRunner, SelfCancellingRunner()),
        FetchRunRequest(message="提取", document_payload=[]),
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [_event_names(frame) for frame in frames] == [["run.failed"]]
    payload = _event_payload(frames[0])
    assert cast(dict[str, object], payload["error"])["code"] == "internal_error"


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
        FetchRunRequest(message="提取", document_payload=[]),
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


async def test_runner_self_cancel_after_queued_terminal_does_not_add_failure() -> None:
    completed = RunEvent(
        run_id=uuid4(),
        event_type="run.completed",
        stage="run",
        status="completed",
        message="完成",
    )
    stream = stream_fetch_run(
        cast(FetchAgentRunner, SelfCancellingRunner((completed,))),
        FetchRunRequest(message="提取", document_payload=[]),
    )

    frames = await asyncio.wait_for(_collect_stream_frames(stream), timeout=1)

    assert [name for frame in frames for name in _event_names(frame)] == [
        "run.completed"
    ]
