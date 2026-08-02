from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import suppress
from time import perf_counter
from typing import Annotated, Literal, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.agents.contracts import (
    AgentCatalog,
    FetchTestCaseCatalog,
    FetchTestCaseContent,
    HealthStatus,
    PublicRunRecord,
    SkillCatalog,
    SkillCatalogItem,
    SkillRole,
    StreamingHealthStatus,
)
from app.agents.fetch.models import FetchRunRequest, MaterialType
from app.agents.fetch.router import UnsupportedMaterialTypeError as RouteUnsupportedError
from app.agents.fetch.runner import FetchAgentRunner, FetchRunProgress
from app.core.errors import (
    AppError,
    InternalError,
    ModelNotConfiguredError,
    RunNotFoundError,
    TestCaseNotFoundError,
)
from app.core.services import AppServices
from app.runtime.events import PublicEventData, RunEvent, encode_sse

_LOGGER = logging.getLogger(__name__)
_TERMINAL_EVENT_TYPES = frozenset({"run.completed", "run.failed"})
type RunnerOutcome = Literal["completed", "cancelled", "app_error", "error"]


class _DuplicateRunEventError(RuntimeError):
    pass


class _CrossRunEventError(RuntimeError):
    pass


def _get_services(request: Request) -> AppServices:
    return cast(AppServices, request.app.state.services)


ServicesDependency = Annotated[AppServices, Depends(_get_services)]


def create_api_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/health", response_model=HealthStatus)
    async def health(  # pyright: ignore[reportUnusedFunction]
        services: ServicesDependency,
    ) -> HealthStatus:
        return HealthStatus(
            model_configured=services.model_runtime is not None,
            model=services.registry.startup_model,
            skill_count=len(services.skill_registry.list_metadata()),
            streaming=StreamingHealthStatus(
                heartbeat_interval_ms=services.settings.sse_heartbeat_interval_ms,
                stale_after_ms=services.settings.sse_stale_after_ms,
            ),
        )

    @router.get("/agents", response_model=AgentCatalog)
    async def agents(  # pyright: ignore[reportUnusedFunction]
        services: ServicesDependency,
    ) -> AgentCatalog:
        return AgentCatalog(
            model=services.registry.startup_model,
            items=[item.model_copy(deep=True) for item in services.registry.list_products()],
        )

    @router.get("/agents/fetch/skills", response_model=SkillCatalog)
    async def fetch_skills(  # pyright: ignore[reportUnusedFunction]
        services: ServicesDependency,
    ) -> SkillCatalog:
        material_types_by_skill: dict[str, list[MaterialType]] = {}
        for material_type in sorted(
            services.route_table.covered_types,
            key=lambda item: item.value,
        ):
            try:
                route = services.route_table.select(material_type)
            except RouteUnsupportedError:
                continue
            material_types_by_skill.setdefault(route.skill_id, []).append(material_type)

        items: list[SkillCatalogItem] = []
        for metadata in services.skill_registry.list_metadata():
            if metadata.id == services.route_table.intent_skill:
                role = SkillRole.INTENT
                material_types = sorted(
                    services.route_table.covered_types,
                    key=lambda item: item.value,
                )
            else:
                role = SkillRole.BUSINESS
                material_types = material_types_by_skill.get(metadata.id, [])
            items.append(
                SkillCatalogItem(
                    id=metadata.id,
                    description=metadata.description,
                    enabled=metadata.enabled,
                    content_hash=metadata.content_hash,
                    role=role,
                    material_types=list(material_types),
                )
            )
        return SkillCatalog(items=items)

    @router.get("/agents/fetch/test-cases", response_model=FetchTestCaseCatalog)
    async def fetch_test_cases(  # pyright: ignore[reportUnusedFunction]
        services: ServicesDependency,
    ) -> FetchTestCaseCatalog:
        return FetchTestCaseCatalog(
            items=[
                item.model_copy(deep=True)
                for item in services.test_case_registry.list_metadata()
            ]
        )

    @router.get(
        "/agents/fetch/test-cases/{case_id}",
        response_model=FetchTestCaseContent,
    )
    async def fetch_test_case(  # pyright: ignore[reportUnusedFunction]
        case_id: str,
        services: ServicesDependency,
    ) -> FetchTestCaseContent:
        try:
            return services.test_case_registry.get(case_id)
        except KeyError:
            raise TestCaseNotFoundError() from None

    @router.get("/runs/{run_id}", response_model=PublicRunRecord)
    async def run_record(  # pyright: ignore[reportUnusedFunction]
        run_id: UUID,
        services: ServicesDependency,
    ) -> PublicRunRecord:
        record = await services.run_store.get(run_id)
        if record is None:
            raise RunNotFoundError()
        public_payload = record.model_copy(deep=True).model_dump(mode="json", warnings="none")
        return PublicRunRecord.model_validate(public_payload)

    @router.post("/agents/fetch/runs", response_class=StreamingResponse)
    async def run_fetch_agent(  # pyright: ignore[reportUnusedFunction]
        request: FetchRunRequest,
        services: ServicesDependency,
    ) -> StreamingResponse:
        if (
            services.model_runtime is None
            or services.pydantic_runtime is None
            or services.fetch_runner is None
        ):
            raise ModelNotConfiguredError()
        return StreamingResponse(
            stream_fetch_run(
                services.fetch_runner,
                request,
                heartbeat_interval_ms=services.settings.sse_heartbeat_interval_ms,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    return router


async def stream_fetch_run(
    runner: FetchAgentRunner,
    request: FetchRunRequest,
    *,
    heartbeat_interval_ms: int,
) -> AsyncGenerator[str]:
    if heartbeat_interval_ms <= 0:
        raise ValueError("heartbeat_interval_ms must be positive")
    heartbeat_interval_seconds = heartbeat_interval_ms / 1_000
    stream_started_at = perf_counter()
    queue: asyncio.Queue[RunEvent] = asyncio.Queue()
    progress = FetchRunProgress()
    runner_task = asyncio.create_task(
        runner.run(request, emit=queue.put, progress=progress)
    )
    terminal_received = False
    stream_run_id: UUID | None = None
    trace_available = False
    seen_event_ids: set[UUID] = set()
    event_task: asyncio.Task[RunEvent] | None = None
    runner_result_retrieved = False

    def accept(event: RunEvent) -> bool:
        nonlocal stream_run_id
        nonlocal trace_available

        if event.event_id in seen_event_ids:
            _safe_warning("runner event", _DuplicateRunEventError())
            return False
        seen_event_ids.add(event.event_id)
        if stream_run_id is None:
            stream_run_id = event.run_id
        elif event.run_id != stream_run_id:
            _safe_warning("runner event", _CrossRunEventError())
            return False
        if event.data is not None:
            trace_available = trace_available or event.data.trace_available is True
        return True

    try:
        yield ": keep-alive\n\n"
        while not terminal_received:
            if event_task is None:
                event_task = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait(
                {event_task, runner_task},
                timeout=heartbeat_interval_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                yield ": keep-alive\n\n"
                continue
            if event_task in done:
                event = event_task.result()
                event_task = None
                if not accept(event):
                    continue
                terminal_received = event.event_type in _TERMINAL_EVENT_TYPES
                yield encode_sse(event)
                continue

            event_task.cancel()
            with suppress(asyncio.CancelledError):
                await event_task
            event_task = None
            runner_result_retrieved = True
            runner_outcome = await _runner_outcome(runner_task)

            while not queue.empty() and not terminal_received:
                event = queue.get_nowait()
                if not accept(event):
                    continue
                terminal_received = event.event_type in _TERMINAL_EVENT_TYPES
                yield encode_sse(event)

            if not terminal_received:
                match runner_outcome:
                    case "completed" | "cancelled" | "app_error" | "error":
                        public_error = InternalError(stage="run")
                yield encode_sse(
                    RunEvent(
                        run_id=stream_run_id or uuid4(),
                        event_type="run.failed",
                        stage=public_error.stage or "run",
                        status="failed",
                        message=public_error.message,
                        error=public_error.to_public_error(),
                        usage_delta=progress.usage_snapshot(),
                        data=PublicEventData(
                            trace_available=trace_available,
                            model_request_count=progress.usage.requests,
                            run_count=progress.run_count,
                            duration_ms=max(
                                (perf_counter() - stream_started_at) * 1000,
                                0.0,
                            ),
                        ),
                    )
                )
                terminal_received = True
    finally:
        if event_task is not None and not event_task.done():
            event_task.cancel()
            with suppress(asyncio.CancelledError):
                await event_task
        if not runner_task.done():
            runner_task.cancel()
        if not runner_result_retrieved:
            try:
                await runner_task
            except asyncio.CancelledError:
                pass
            except AppError:
                pass
            except Exception as error:
                _safe_warning("runner task", error)


async def _runner_outcome(task: asyncio.Task[object]) -> RunnerOutcome:
    try:
        await task
    except asyncio.CancelledError:
        return "cancelled"
    except AppError:
        return "app_error"
    except Exception as error:
        _safe_warning("runner task", error)
        return "error"
    return "completed"


def _safe_warning(stage: str, error: BaseException) -> None:
    with suppress(BaseException):
        _LOGGER.warning(
            "%s failed (%s)",
            stage,
            type(error).__name__,
        )
