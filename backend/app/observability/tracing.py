from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from string import Formatter

import logfire
from opentelemetry import trace as otel_trace
from pydantic import SecretStr
from pydantic_ai import Agent, InstrumentationSettings

from app.core.config import Settings

_LOGGER = logging.getLogger(__name__)
_FORMATTER = Formatter()
_TRACE_FIELDS = frozenset({"trace_id", "span_id"})
_MAX_TRACE_ID = 1 << 128
_MAX_SPAN_ID = 1 << 64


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
        )
        Agent.instrument_all(InstrumentationSettings(include_content=False))
    except Exception as error:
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
        self._enabled = _token_is_present(token) and (enabled if enabled is not None else True)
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
        except Exception as error:
            _warn_failure("span creation", error)

        if span_manager is None:
            yield _EMPTY_TRACE_HANDLE
            return

        entered = False
        try:
            span_manager.__enter__()
            entered = True
        except Exception as error:
            _warn_failure("span entry", error)

        if not entered:
            yield _EMPTY_TRACE_HANDLE
            return

        handle = _EMPTY_TRACE_HANDLE
        try:
            handle = self._current_trace_handle()
        except Exception as error:
            _warn_failure("trace metadata", error)

        try:
            yield handle
        except BaseException as business_error:
            try:
                span_manager.__exit__(
                    type(business_error),
                    business_error,
                    business_error.__traceback__,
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
    with suppress(Exception):
        _LOGGER.warning(
            "Optional observability %s failed (%s); continuing without trace linkage",
            stage,
            type(error).__name__,
        )
