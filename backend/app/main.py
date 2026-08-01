from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import logfire
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic_ai.usage import UsageLimits

from app.agents.contracts import ErrorEnvelope
from app.agents.fetch.router import FetchRouteTable
from app.agents.fetch.runner import DEFAULT_FETCH_VALIDATORS, FetchAgentRunner
from app.agents.registry import AgentRegistry
from app.api.routes import create_api_router
from app.core.config import Settings
from app.core.errors import AppError, InvalidDocumentPayloadError
from app.core.services import AppServices
from app.observability.tracing import TraceManager, configure_observability
from app.runtime.model import ModelRuntime, create_model_runtime
from app.runtime.pydantic_runtime import PydanticFetchRuntime
from app.runtime.skills import SkillRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore

_LOGGER = logging.getLogger(__name__)
_BACKEND_ROOT = Path(__file__).resolve().parents[1]


def create_app(*, services: AppServices | None = None) -> FastAPI:
    injected_services = services
    cors_origins: list[str] = []
    if injected_services is not None:
        cors_origins.extend(injected_services.settings.cors_origins)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        if injected_services is not None:
            app.state.services = injected_services
            yield
            return

        settings = Settings()
        cors_origins[:] = settings.cors_origins
        owned_services = await _build_default_services(settings)
        app.state.services = owned_services
        try:
            yield
        finally:
            await _shutdown_default_services(owned_services)

    app = FastAPI(lifespan=lifespan)
    if injected_services is not None:
        app.state.services = injected_services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )
    app.include_router(create_api_router())

    @app.exception_handler(AppError)
    async def app_error_handler(  # pyright: ignore[reportUnusedFunction]
        request: Request,
        error: AppError,
    ) -> JSONResponse:
        del request
        envelope = ErrorEnvelope(error=error.to_public_error())
        return JSONResponse(
            status_code=error.http_status,
            content=envelope.model_dump(mode="json", exclude_none=True),
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(  # pyright: ignore[reportUnusedFunction]
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        del request, error
        public_error = InvalidDocumentPayloadError()
        envelope = ErrorEnvelope(error=public_error.to_public_error())
        return JSONResponse(
            status_code=public_error.http_status,
            content=envelope.model_dump(mode="json", exclude_none=True),
        )

    return app


async def _build_default_services(settings: Settings) -> AppServices:
    skill_registry = SkillRegistry(_BACKEND_ROOT / "skills" / "fetch")
    route_table = FetchRouteTable.load(_BACKEND_ROOT / "config" / "fetch-routes.yml")
    route_table.validate_references(
        skill_ids={metadata.id for metadata in skill_registry.list_metadata()},
        validator_ids=DEFAULT_FETCH_VALIDATORS,
    )
    conversation_store = InMemoryConversationStore()
    run_store = InMemoryRunStore()
    observability_enabled = configure_observability(settings)
    model_runtime: ModelRuntime | None = None
    try:
        trace_manager = TraceManager(
            settings.logfire_token,
            settings.logfire_trace_url_template,
            enabled=observability_enabled,
        )
        model_runtime = create_model_runtime(settings)
        pydantic_runtime: PydanticFetchRuntime | None = None
        fetch_runner: FetchAgentRunner | None = None
        if model_runtime is not None:
            pydantic_runtime = PydanticFetchRuntime(
                model_runtime.model,
                skill_registry,
                route_table,
            )
            fetch_runner = FetchAgentRunner(
                runtime=pydantic_runtime,
                route_table=route_table,
                validators=DEFAULT_FETCH_VALIDATORS,
                conversation_store=conversation_store,
                run_store=run_store,
                trace_manager=trace_manager,
                model_name=model_runtime.model_name,
                usage_limits=UsageLimits(
                    request_limit=settings.run_request_limit,
                    total_tokens_limit=settings.run_total_token_limit,
                    output_tokens_limit=settings.run_output_token_limit,
                ),
                thinking_resolver=model_runtime,
            )
        return AppServices(
            settings=settings,
            registry=AgentRegistry(startup_model=settings.deepseek_model),
            skill_registry=skill_registry,
            route_table=route_table,
            conversation_store=conversation_store,
            run_store=run_store,
            trace_manager=trace_manager,
            model_runtime=model_runtime,
            pydantic_runtime=pydantic_runtime,
            fetch_runner=fetch_runner,
        )
    except BaseException:
        await _rollback_default_build(
            model_runtime,
            settings=settings,
            observability_enabled=observability_enabled,
        )
        raise


async def _shutdown_default_services(services: AppServices) -> None:
    primary_control_error: BaseException | None = None
    if services.model_runtime is not None:
        try:
            await services.model_runtime.close()
        except BaseException as error:
            primary_control_error = _handle_shutdown_error(
                "model client close",
                error,
                primary_control_error,
            )

    if services.settings.logfire_token is not None:
        try:
            logfire.force_flush(timeout_millis=3000)
        except BaseException as error:
            primary_control_error = _handle_shutdown_error(
                "Logfire flush",
                error,
                primary_control_error,
            )

    if primary_control_error is not None:
        raise primary_control_error


async def _rollback_default_build(
    model_runtime: ModelRuntime | None,
    *,
    settings: Settings,
    observability_enabled: bool,
) -> None:
    if model_runtime is not None:
        try:
            await model_runtime.close()
        except BaseException as error:
            _safe_shutdown_warning("model client rollback", error)

    if observability_enabled and settings.logfire_token is not None:
        try:
            logfire.force_flush(timeout_millis=3000)
        except BaseException as error:
            _safe_shutdown_warning("Logfire rollback flush", error)


def _handle_shutdown_error(
    stage: str,
    error: BaseException,
    primary_control_error: BaseException | None,
) -> BaseException | None:
    if isinstance(error, Exception):
        _safe_shutdown_warning(stage, error)
        return primary_control_error
    if primary_control_error is None:
        return error
    _safe_shutdown_warning(stage, error)
    return primary_control_error


def _safe_shutdown_warning(stage: str, error: BaseException) -> None:
    with suppress(BaseException):
        _LOGGER.warning(
            "Optional shutdown %s failed (%s)",
            stage,
            type(error).__name__,
        )


app = create_app()
