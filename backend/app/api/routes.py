from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from contextlib import suppress
from pathlib import Path
from typing import Annotated, Literal, Never, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import JsonValue

from app.agents.contracts import (
    AgentCatalog,
    HealthStatus,
    PublicRunRecord,
    SkillCatalog,
    SkillCatalogItem,
    SkillRole,
)
from app.agents.fetch.models import FetchRunRequest, MaterialType
from app.agents.fetch.router import UnsupportedMaterialTypeError as RouteUnsupportedError
from app.agents.fetch.runner import FetchAgentRunner
from app.core.errors import AppError, InternalError, ModelNotConfiguredError, RunNotFoundError
from app.core.services import AppServices
from app.runtime.events import PublicEventData, RunEvent, encode_sse

_LOGGER = logging.getLogger(__name__)
_EXAMPLE_PATH = (
    Path(__file__).resolve().parents[3]
    / "examples"
    / "fetch-agent"
    / "balance-sheet-input.json"
)
_TERMINAL_EVENT_TYPES = frozenset({"run.completed", "run.failed"})
type RunnerOutcome = Literal["completed", "cancelled", "app_error", "error"]


def _reject_json_constant(value: str) -> Never:
    raise ValueError(f"non-standard JSON constant is not allowed: {value}")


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

    @router.get("/examples/fetch/balance-sheet")
    async def balance_sheet_example(  # pyright: ignore[reportUnusedFunction]
    ) -> JSONResponse:
        try:
            raw = _EXAMPLE_PATH.read_text(encoding="utf-8")
            payload = cast(
                JsonValue,
                json.loads(raw, parse_constant=_reject_json_constant),
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            _safe_warning("example read", error)
            raise InternalError() from error
        return JSONResponse(content=payload)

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
            stream_fetch_run(services.fetch_runner, request),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    return router


async def stream_fetch_run(
    runner: FetchAgentRunner,
    request: FetchRunRequest,
) -> AsyncGenerator[str]:
    queue: asyncio.Queue[RunEvent] = asyncio.Queue()
    runner_task = asyncio.create_task(runner.run(request, emit=queue.put))
    terminal_received = False
    last_run_id: UUID | None = None
    trace_available = False
    event_task: asyncio.Task[RunEvent] | None = None
    runner_result_retrieved = False

    try:
        while not terminal_received:
            event_task = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait(
                {event_task, runner_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if event_task in done:
                event = event_task.result()
                event_task = None
                last_run_id = event.run_id
                trace_available = trace_available or (
                    event.data is not None and event.data.trace_available is True
                )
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
                last_run_id = event.run_id
                trace_available = trace_available or (
                    event.data is not None and event.data.trace_available is True
                )
                terminal_received = event.event_type in _TERMINAL_EVENT_TYPES
                yield encode_sse(event)

            if not terminal_received:
                match runner_outcome:
                    case "completed" | "cancelled" | "app_error" | "error":
                        public_error = InternalError(stage="run")
                yield encode_sse(
                    RunEvent(
                        run_id=last_run_id or uuid4(),
                        event_type="run.failed",
                        stage=public_error.stage or "run",
                        status="failed",
                        message=public_error.message,
                        error=public_error.to_public_error(),
                        data=PublicEventData(trace_available=trace_available),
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
