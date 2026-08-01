from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Generator, Sequence
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass
from string import Formatter
from typing import cast

import logfire
from logfire.types import ExceptionCallbackHelper
from opentelemetry import trace as otel_trace
from opentelemetry.context import Context
from opentelemetry.trace import (
    Link,
    Span,
    SpanKind,
    Status,
    StatusCode,
    Tracer,
    TracerProvider,
)
from opentelemetry.util.types import Attributes, AttributeValue
from pydantic import SecretStr
from pydantic_ai import Agent, InstrumentationSettings

from app.core.config import Settings
from app.core.errors import AppError

_LOGGER = logging.getLogger(__name__)
_FORMATTER = Formatter()
_TRACE_FIELDS = frozenset({"trace_id", "span_id"})
_MAX_TRACE_ID = 1 << 128
_MAX_SPAN_ID = 1 << 64
_SANITIZED_EXCEPTION_MESSAGE = "instrumented operation failed"


@dataclass(frozen=True, slots=True)
class TraceHandle:
    trace_id: str | None
    span_id: str | None
    logfire_url: str | None


_EMPTY_TRACE_HANDLE = TraceHandle(trace_id=None, span_id=None, logfire_url=None)


def configure_observability(settings: Settings) -> bool:
    token = settings.logfire_token
    if token is None:
        return False

    try:
        logfire.configure(
            token=token.get_secret_value(),
            send_to_logfire="if-token-present",
            service_name="xindai-agent-demo",
            advanced=logfire.AdvancedOptions(
                exception_callback=_sanitize_recorded_exception,
            ),
        )
        tracer_provider = _PydanticInstrumentationTracerProvider(
            otel_trace.get_tracer_provider()
        )
        Agent.instrument_all(
            InstrumentationSettings(
                tracer_provider=tracer_provider,
                include_content=False,
            )
        )
    except BaseException as error:
        _warn_failure("initialization", error)
        return False
    return True


class TraceManager:
    __slots__ = ("_enabled", "_url_template")

    def __init__(
        self,
        token: SecretStr | str | None,
        url_template: str | None,
        *,
        enabled: bool | None = None,
    ) -> None:
        self._enabled = _token_is_present(token) and enabled is True
        self._url_template = _validate_url_template(url_template)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(enabled={self._enabled!r}, "
            f"has_url_template={self._url_template is not None!r})"
        )

    def format_url(self, trace_id: str, span_id: str) -> str | None:
        if self._url_template is None:
            return None
        return self._url_template.format(trace_id=trace_id, span_id=span_id)

    @asynccontextmanager
    async def run_span(self, run_id: str) -> AsyncGenerator[TraceHandle]:
        if not self._enabled:
            yield _EMPTY_TRACE_HANDLE
            return

        span_manager = None
        try:
            span_manager = logfire.span("fetch_agent_run", run_id=str(run_id))
        except BaseException as error:
            _warn_failure("span creation", error)

        if span_manager is None:
            yield _EMPTY_TRACE_HANDLE
            return

        entered = False
        try:
            span_manager.__enter__()
            entered = True
        except BaseException as error:
            _warn_failure("span entry", error)

        if not entered:
            yield _EMPTY_TRACE_HANDLE
            return

        handle = _EMPTY_TRACE_HANDLE
        try:
            handle = self._current_trace_handle()
        except BaseException as error:
            _warn_failure("trace metadata", error)

        try:
            yield handle
        except BaseException as business_error:
            try:
                _set_safe_error_attributes(otel_trace.get_current_span(), business_error)
            except BaseException as metadata_error:
                _warn_failure("error metadata", metadata_error)
            sanitized_error = _SanitizedTelemetryError()
            try:
                span_manager.__exit__(
                    type(sanitized_error),
                    sanitized_error,
                    None,
                )
            except BaseException as exit_error:
                _warn_failure("span exit", exit_error)
            raise
        else:
            try:
                span_manager.__exit__(None, None, None)
            except BaseException as exit_error:
                _warn_failure("span exit", exit_error)

    def _current_trace_handle(self) -> TraceHandle:
        current_span = otel_trace.get_current_span()
        if not current_span.is_recording():
            return _EMPTY_TRACE_HANDLE

        context = current_span.get_span_context()
        trace_id = context.trace_id
        span_id = context.span_id
        if (
            not context.is_valid
            or isinstance(trace_id, bool)
            or isinstance(span_id, bool)
            or not 0 < trace_id < _MAX_TRACE_ID
            or not 0 < span_id < _MAX_SPAN_ID
        ):
            return _EMPTY_TRACE_HANDLE

        trace_id_hex = f"{trace_id:032x}"
        span_id_hex = f"{span_id:016x}"
        return TraceHandle(
            trace_id=trace_id_hex,
            span_id=span_id_hex,
            logfire_url=self.format_url(trace_id_hex, span_id_hex),
        )


class _SanitizedTelemetryError(Exception):
    def __init__(self) -> None:
        super().__init__(_SANITIZED_EXCEPTION_MESSAGE)


class _PydanticInstrumentationTracerProvider(TracerProvider):
    def __init__(self, delegate: TracerProvider) -> None:
        self._delegate = delegate

    def get_tracer(
        self,
        instrumenting_module_name: str,
        instrumenting_library_version: str | None = None,
        schema_url: str | None = None,
        attributes: Attributes = None,
    ) -> Tracer:
        return cast(
            Tracer,
            _PydanticInstrumentationTracer(
                self._delegate.get_tracer(
                    instrumenting_module_name,
                    instrumenting_library_version,
                    schema_url,
                    attributes,
                )
            )
        )


class _PydanticInstrumentationTracer:
    def __init__(self, delegate: Tracer) -> None:
        self._delegate = delegate

    @contextmanager
    def start_as_current_span(
        self,
        name: str,
        context: Context | None = None,
        kind: SpanKind = SpanKind.INTERNAL,
        attributes: Attributes = None,
        links: Sequence[Link] | None = None,
        start_time: int | None = None,
        record_exception: bool = True,
        set_status_on_exception: bool = True,
        end_on_exit: bool = True,
    ) -> Generator[Span, None, None]:
        with self._delegate.start_as_current_span(
            name,
            context=context,
            kind=kind,
            attributes=attributes,
            links=links,
            start_time=start_time,
            record_exception=record_exception,
            set_status_on_exception=False,
            end_on_exit=end_on_exit,
        ) as span:
            try:
                yield span
            except Exception:
                if set_status_on_exception:
                    try:
                        span.set_status(StatusCode.ERROR)
                    except BaseException as status_error:
                        _warn_failure("instrumentation status", status_error)
                raise

    def start_span(
        self,
        name: str,
        context: Context | None = None,
        kind: SpanKind = SpanKind.INTERNAL,
        attributes: Attributes = None,
        links: Sequence[Link] | None = None,
        start_time: int | None = None,
        record_exception: bool = True,
        set_status_on_exception: bool = True,
    ) -> Span:
        return self._delegate.start_span(
            name,
            context=context,
            kind=kind,
            attributes=attributes,
            links=links,
            start_time=start_time,
            record_exception=record_exception,
            set_status_on_exception=set_status_on_exception,
        )


def _sanitize_recorded_exception(helper: ExceptionCallbackHelper) -> None:
    helper.no_record_exception()
    safe_attributes = _safe_error_attributes(helper.exception)
    try:
        existing_attributes = helper.span.attributes or {}
        for name in tuple(safe_attributes):
            existing_value = existing_attributes.get(name)
            if existing_value is not None:
                safe_attributes[name] = existing_value
    except BaseException as attributes_error:
        _warn_failure("exception attribute read", attributes_error)

    try:
        helper.span.set_attributes(safe_attributes)
    except BaseException as attributes_error:
        _warn_failure("exception attributes", attributes_error)

    try:
        if helper.span.status.status_code is StatusCode.ERROR:
            helper.span.set_status(Status(StatusCode.ERROR))
    except BaseException as status_error:
        _warn_failure("exception status", status_error)

    try:
        helper.span.add_event(
            "exception",
            attributes={
                "exception.type": safe_attributes["error.type"],
                "exception.message": _SANITIZED_EXCEPTION_MESSAGE,
                **safe_attributes,
            },
        )
    except BaseException as event_error:
        _warn_failure("exception event", event_error)


def _safe_error_attributes(error: BaseException) -> dict[str, AttributeValue]:
    attributes: dict[str, AttributeValue] = {"error.type": type(error).__name__}
    if isinstance(error, AppError):
        attributes["error.code"] = error.code
        if error.stage is not None:
            attributes["error.stage"] = error.stage
    return attributes


def _set_safe_error_attributes(span: Span, error: BaseException) -> None:
    span.set_attributes(_safe_error_attributes(error))


def _token_is_present(token: SecretStr | str | None) -> bool:
    if token is None:
        return False
    value = token.get_secret_value() if isinstance(token, SecretStr) else token
    return bool(value.strip())


def _validate_url_template(url_template: str | None) -> str | None:
    if url_template is None:
        return None

    try:
        parts = list(_FORMATTER.parse(url_template))
    except ValueError as error:
        raise ValueError("invalid trace URL template: malformed braces") from error

    for _, field_name, format_spec, conversion in parts:
        if field_name is None:
            continue
        if field_name not in _TRACE_FIELDS:
            raise ValueError("trace URL template may only use {trace_id} and {span_id}")
        if conversion is not None:
            raise ValueError("trace URL template does not allow conversion flags")
        if format_spec:
            raise ValueError("trace URL template does not allow format specifications")

    fields = _scan_template_fields(url_template)
    if "trace_id" not in fields:
        raise ValueError("trace URL template must include {trace_id}")
    return url_template


def _scan_template_fields(url_template: str) -> set[str]:
    fields: set[str] = set()
    position = 0
    while position < len(url_template):
        character = url_template[position]
        if character == "{" and url_template[position : position + 2] == "{{":
            position += 2
            continue
        if character == "}" and url_template[position : position + 2] == "}}":
            position += 2
            continue
        if character != "{":
            position += 1
            continue

        closing_brace = url_template.find("}", position + 1)
        if closing_brace < 0:
            raise ValueError("invalid trace URL template: malformed braces")
        field_expression = url_template[position + 1 : closing_brace]
        if field_expression in _TRACE_FIELDS:
            fields.add(field_expression)
        elif ":" in field_expression:
            raise ValueError("trace URL template does not allow format specifications")
        elif "!" in field_expression:
            raise ValueError("trace URL template does not allow conversion flags")
        else:
            raise ValueError("trace URL template may only use {trace_id} and {span_id}")
        position = closing_brace + 1
    return fields


def _warn_failure(stage: str, error: BaseException) -> None:
    with suppress(BaseException):
        _LOGGER.warning(
            "Optional observability %s failed (%s); continuing without trace linkage",
            stage,
            type(error).__name__,
        )
