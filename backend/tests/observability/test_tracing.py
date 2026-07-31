from __future__ import annotations

from types import TracebackType
from typing import Any, Never

import logfire
import pytest
from opentelemetry.trace import SpanContext, TraceFlags, TraceState
from pydantic import SecretStr
from pydantic_ai import Agent, InstrumentationSettings
from pytest import LogCaptureFixture, MonkeyPatch

from app.core.config import Settings
from app.observability.tracing import TraceHandle, TraceManager, configure_observability


class _CurrentSpan:
    def __init__(self, context: object, *, recording: bool = True) -> None:
        self._context = context
        self._recording = recording

    def is_recording(self) -> bool:
        return self._recording

    def get_span_context(self) -> object:
        return self._context


class _SpanManager:
    def __init__(
        self,
        *,
        enter_error: BaseException | None = None,
        exit_error: BaseException | None = None,
        suppress: bool = False,
    ) -> None:
        self.enter_error = enter_error
        self.exit_error = exit_error
        self.suppress = suppress
        self.entered = False
        self.exit_calls: list[
            tuple[type[BaseException] | None, BaseException | None, TracebackType | None]
        ] = []

    def __enter__(self) -> _SpanManager:
        if self.enter_error is not None:
            raise self.enter_error
        self.entered = True
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        self.exit_calls.append((exc_type, exc, traceback))
        if self.exit_error is not None:
            raise self.exit_error
        return self.suppress


class _ObservabilityAbort(BaseException):
    pass


def _settings(token: str | None) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        logfire_token=SecretStr(token) if token is not None else None,
    )


def _valid_context() -> SpanContext:
    return SpanContext(
        trace_id=int("ABCDEF0123456789ABCDEF0123456789", 16),
        span_id=int("ABCDEF0123456789", 16),
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
        trace_state=TraceState(),
    )


def _install_active_span(
    monkeypatch: MonkeyPatch,
    span_manager: _SpanManager,
    *,
    current_span: object | None = None,
) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def fake_span(name: str, **attributes: object) -> _SpanManager:
        captured["name"] = name
        captured["attributes"] = attributes
        return span_manager

    monkeypatch.setattr(logfire, "span", fake_span)
    if current_span is not None:
        monkeypatch.setattr(
            "app.observability.tracing.otel_trace.get_current_span",
            lambda: current_span,
        )
    return captured


def _capture_observability_calls(monkeypatch: MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def fake_span(*args: object, **kwargs: object) -> _SpanManager:
        calls.append("logfire.span")
        return _SpanManager()

    def fake_current_span() -> _CurrentSpan:
        calls.append("otel.get_current_span")
        return _CurrentSpan(_valid_context())

    monkeypatch.setattr(logfire, "span", fake_span)
    monkeypatch.setattr(
        "app.observability.tracing.otel_trace.get_current_span",
        fake_current_span,
    )
    return calls


def test_trace_url_uses_configured_template() -> None:
    manager = TraceManager(
        token=None,
        url_template="https://logfire.example/traces/{trace_id}?span={span_id}",
    )

    assert manager.format_url("a" * 32, "b" * 16) == (
        f"https://logfire.example/traces/{'a' * 32}?span={'b' * 16}"
    )


def test_format_url_does_not_require_an_enabled_token() -> None:
    manager = TraceManager(token=None, url_template="https://example.invalid/{trace_id}")

    assert manager.format_url("a" * 32, "b" * 16) == f"https://example.invalid/{'a' * 32}"


def test_trace_url_is_none_without_a_template() -> None:
    manager = TraceManager(token="token", url_template=None)

    assert manager.format_url("a" * 32, "b" * 16) is None


def test_trace_template_allows_repeated_fields_and_escaped_braces() -> None:
    manager = TraceManager(
        token=None,
        url_template="https://example.invalid/{{trace}}/{trace_id}/{trace_id}/{span_id}",
    )

    assert manager.format_url("a" * 32, "b" * 16) == (
        f"https://example.invalid/{{trace}}/{'a' * 32}/{'a' * 32}/{'b' * 16}"
    )


def test_invalid_trace_template_fails_at_startup() -> None:
    with pytest.raises(ValueError, match="trace_id"):
        TraceManager(token=None, url_template="https://example.invalid/static")


@pytest.mark.parametrize(
    ("template", "message"),
    [
        ("https://example.invalid/{unknown}/{trace_id}", "only"),
        ("https://example.invalid/{trace_id.value}", "only"),
        ("https://example.invalid/{trace_id[0]}", "only"),
        ("https://example.invalid/{}/{trace_id}", "only"),
        ("https://example.invalid/{0}/{trace_id}", "only"),
        ("https://example.invalid/{trace_id!r}", "conversion"),
        ("https://example.invalid/{trace_id:>32}", "format"),
        ("https://example.invalid/{trace_id:}", "format"),
        ("https://example.invalid/{trace_id", "invalid"),
        ("https://example.invalid/trace_id}", "invalid"),
    ],
)
def test_trace_template_rejects_unsafe_formatting(template: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        TraceManager(token=None, url_template=template)


def test_logfire_configuration_disables_content_capture(monkeypatch: MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_configure(**kwargs: object) -> None:
        captured.update(kwargs)

    def fake_instrument(settings: InstrumentationSettings) -> None:
        captured["settings"] = settings

    monkeypatch.setattr(logfire, "configure", fake_configure)
    monkeypatch.setattr(Agent, "instrument_all", fake_instrument)

    assert configure_observability(_settings("top-secret-token")) is True
    assert captured["token"] == "top-secret-token"
    assert captured["send_to_logfire"] == "if-token-present"
    assert captured["service_name"] == "xindai-agent-demo"
    assert isinstance(captured["settings"], InstrumentationSettings)
    assert captured["settings"].include_content is False


def test_configuration_without_token_does_not_call_logfire(monkeypatch: MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_configure(**kwargs: object) -> None:
        calls.append("logfire.configure")

    def fake_instrument(settings: InstrumentationSettings) -> None:
        calls.append("Agent.instrument_all")

    monkeypatch.setattr(logfire, "configure", fake_configure)
    monkeypatch.setattr(Agent, "instrument_all", fake_instrument)

    assert configure_observability(_settings(None)) is False
    assert calls == []


@pytest.mark.parametrize("failing_stage", ["configure", "instrument"])
def test_configuration_failure_is_safe_and_does_not_expose_secrets(
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
    failing_stage: str,
) -> None:
    secret = "must-never-appear"
    instrumented = False

    def fake_configure(**kwargs: object) -> None:
        if failing_stage == "configure":
            raise RuntimeError(f"provider rejected {secret}")

    def fake_instrument(settings: InstrumentationSettings) -> None:
        nonlocal instrumented
        instrumented = True
        if failing_stage == "instrument":
            raise RuntimeError(f"instrument rejected {secret}")

    monkeypatch.setattr(logfire, "configure", fake_configure)
    monkeypatch.setattr(Agent, "instrument_all", fake_instrument)

    assert configure_observability(_settings(secret)) is False
    assert secret not in caplog.text
    assert "RuntimeError" in caplog.text
    assert instrumented is (failing_stage == "instrument")


@pytest.mark.parametrize("failing_stage", ["configure", "instrument"])
def test_configuration_base_exception_degrades_without_exposing_secrets(
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
    failing_stage: str,
) -> None:
    secret = "base-exception-secret"

    def fake_configure(**kwargs: object) -> None:
        if failing_stage == "configure":
            raise _ObservabilityAbort(secret)

    def fake_instrument(settings: InstrumentationSettings) -> None:
        if failing_stage == "instrument":
            raise _ObservabilityAbort(secret)

    monkeypatch.setattr(logfire, "configure", fake_configure)
    monkeypatch.setattr(Agent, "instrument_all", fake_instrument)

    assert configure_observability(_settings(secret)) is False
    assert secret not in caplog.text
    assert "_ObservabilityAbort" in caplog.text


def test_logging_base_exception_does_not_escape_observability_failure(
    monkeypatch: MonkeyPatch,
) -> None:
    def fail_configure(**kwargs: object) -> Never:
        raise RuntimeError("configuration failed")

    def fail_warning(*args: object, **kwargs: object) -> Never:
        raise _ObservabilityAbort("logging failed")

    monkeypatch.setattr(logfire, "configure", fail_configure)
    monkeypatch.setattr("app.observability.tracing._LOGGER.warning", fail_warning)

    assert configure_observability(_settings("token")) is False


def test_trace_manager_and_handle_repr_do_not_expose_token() -> None:
    secret = "must-never-appear"
    manager = TraceManager(token=SecretStr(secret), url_template=None)
    handle = TraceHandle(trace_id=None, span_id=None, logfire_url=None)

    assert secret not in repr(manager)
    assert secret not in repr(handle)
    assert not hasattr(manager, "token")


async def test_disabled_run_span_yields_empty_handle_without_logfire(
    monkeypatch: MonkeyPatch,
) -> None:
    calls = _capture_observability_calls(monkeypatch)
    manager = TraceManager(token=None, url_template="https://example.invalid/{trace_id}")

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)
    assert calls == []


async def test_enabled_override_cannot_activate_span_without_token(
    monkeypatch: MonkeyPatch,
) -> None:
    calls = _capture_observability_calls(monkeypatch)
    manager = TraceManager(token=None, url_template=None, enabled=True)

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)
    assert calls == []


async def test_manager_with_token_defaults_to_disabled_without_configuration_result(
    monkeypatch: MonkeyPatch,
) -> None:
    calls = _capture_observability_calls(monkeypatch)
    manager = TraceManager(
        token="token",
        url_template="https://example.invalid/{trace_id}",
    )

    assert manager.format_url("a" * 32, "b" * 16) == f"https://example.invalid/{'a' * 32}"
    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)
    assert calls == []


async def test_failed_configuration_result_keeps_manager_disabled(
    monkeypatch: MonkeyPatch,
) -> None:
    def fail_configure(**kwargs: object) -> Never:
        raise RuntimeError("configuration failed")

    monkeypatch.setattr(logfire, "configure", fail_configure)
    configured = configure_observability(_settings("token"))
    calls = _capture_observability_calls(monkeypatch)
    manager = TraceManager(token="token", url_template=None, enabled=configured)

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)
    assert configured is False
    assert calls == []


async def test_valid_otel_span_context_generates_strict_lowercase_ids_and_url(
    monkeypatch: MonkeyPatch,
) -> None:
    span_manager = _SpanManager()
    captured = _install_active_span(
        monkeypatch,
        span_manager,
        current_span=_CurrentSpan(_valid_context()),
    )
    manager = TraceManager(
        token="token",
        url_template="https://logfire.example/traces/{trace_id}?span={span_id}",
        enabled=True,
    )

    async with manager.run_span("run-42") as handle:
        assert handle.trace_id == "abcdef0123456789abcdef0123456789"
        assert handle.span_id == "abcdef0123456789"
        assert handle.logfire_url == (
            "https://logfire.example/traces/abcdef0123456789abcdef0123456789"
            "?span=abcdef0123456789"
        )

    assert captured == {
        "name": "fetch_agent_run",
        "attributes": {"run_id": "run-42"},
    }
    assert span_manager.exit_calls == [(None, None, None)]


@pytest.mark.parametrize(
    "current_span",
    [
        _CurrentSpan(_valid_context(), recording=False),
        _CurrentSpan(
            SpanContext(
                trace_id=0,
                span_id=1,
                is_remote=False,
                trace_flags=TraceFlags(TraceFlags.SAMPLED),
                trace_state=TraceState(),
            )
        ),
        _CurrentSpan(
            type(
                "ZeroContext",
                (),
                {"is_valid": True, "trace_id": 0, "span_id": 0},
            )()
        ),
    ],
)
async def test_non_recording_invalid_or_zero_context_has_no_external_link(
    monkeypatch: MonkeyPatch,
    current_span: object,
) -> None:
    span_manager = _SpanManager()
    _install_active_span(monkeypatch, span_manager, current_span=current_span)
    manager = TraceManager(
        token="token",
        url_template="https://example.invalid/{trace_id}/{span_id}",
        enabled=True,
    )

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)


@pytest.mark.parametrize("failure_stage", ["create", "enter", "read", "url"])
async def test_span_setup_failure_does_not_fail_run(
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
    failure_stage: str,
) -> None:
    secret = "sensitive-payload"
    span_manager = _SpanManager(
        enter_error=RuntimeError(f"enter failed: {secret}") if failure_stage == "enter" else None
    )

    if failure_stage == "create":
        def fail_span(*args: object, **kwargs: object) -> Never:
            raise RuntimeError(f"create failed: {secret}")

        monkeypatch.setattr(logfire, "span", fail_span)
    else:
        current_span: object
        if failure_stage == "read":
            current_span = _CurrentSpan(_valid_context())
            monkeypatch.setattr(
                current_span,
                "get_span_context",
                lambda: (_ for _ in ()).throw(RuntimeError(f"read failed: {secret}")),
            )
        else:
            current_span = _CurrentSpan(_valid_context())
        _install_active_span(monkeypatch, span_manager, current_span=current_span)

    manager = TraceManager(
        token="token",
        url_template="https://example.invalid/{trace_id}/{span_id}",
        enabled=True,
    )
    if failure_stage == "url":
        def fail_format_url(
            self: TraceManager,
            trace_id: str,
            span_id: str,
        ) -> Never:
            raise RuntimeError(f"url failed: {secret}")

        monkeypatch.setattr(TraceManager, "format_url", fail_format_url)

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)

    assert secret not in caplog.text
    assert "RuntimeError" in caplog.text
    if failure_stage == "enter":
        assert span_manager.exit_calls == []
    elif failure_stage != "create":
        assert span_manager.exit_calls == [(None, None, None)]


@pytest.mark.parametrize("failure_stage", ["create", "enter", "metadata"])
async def test_span_base_exception_degrades_and_exits_exactly_once_after_entry(
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
    failure_stage: str,
) -> None:
    secret = "base-exception-observability-secret"
    span_manager = _SpanManager(
        enter_error=_ObservabilityAbort(secret) if failure_stage == "enter" else None
    )

    if failure_stage == "create":
        def fail_span(*args: object, **kwargs: object) -> Never:
            raise _ObservabilityAbort(secret)

        monkeypatch.setattr(logfire, "span", fail_span)
    else:
        current_span = _CurrentSpan(_valid_context())
        if failure_stage == "metadata":
            def fail_context() -> Never:
                raise _ObservabilityAbort(secret)

            monkeypatch.setattr(current_span, "get_span_context", fail_context)
        _install_active_span(monkeypatch, span_manager, current_span=current_span)

    manager = TraceManager(token="token", url_template=None, enabled=True)

    async with manager.run_span("run-1") as handle:
        assert handle == TraceHandle(trace_id=None, span_id=None, logfire_url=None)

    assert secret not in caplog.text
    assert "_ObservabilityAbort" in caplog.text
    if failure_stage == "metadata":
        assert span_manager.exit_calls == [(None, None, None)]
    else:
        assert span_manager.exit_calls == []


async def test_export_failure_does_not_fail_run(monkeypatch: MonkeyPatch) -> None:
    span_manager = _SpanManager(exit_error=_ObservabilityAbort("export failed"))
    _install_active_span(
        monkeypatch,
        span_manager,
        current_span=_CurrentSpan(_valid_context()),
    )
    manager = TraceManager(token="token", url_template=None, enabled=True)

    async with manager.run_span("run-1") as handle:
        assert handle.trace_id == "abcdef0123456789abcdef0123456789"


class _BusinessAbort(BaseException):
    pass


async def test_business_base_exception_is_propagated_even_if_span_suppresses_it(
    monkeypatch: MonkeyPatch,
) -> None:
    span_manager = _SpanManager(suppress=True)
    _install_active_span(
        monkeypatch,
        span_manager,
        current_span=_CurrentSpan(_valid_context()),
    )
    manager = TraceManager(token="token", url_template=None, enabled=True)
    original = _BusinessAbort("business failed")

    with pytest.raises(_BusinessAbort) as caught:
        async with manager.run_span("run-1"):
            raise original

    assert caught.value is original
    assert span_manager.exit_calls[0][0] is _BusinessAbort
    assert span_manager.exit_calls[0][1] is original


async def test_business_exception_wins_when_span_exit_also_fails(
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
) -> None:
    secret = "replacement-sensitive-payload"
    span_manager = _SpanManager(exit_error=_ObservabilityAbort(secret))
    _install_active_span(
        monkeypatch,
        span_manager,
        current_span=_CurrentSpan(_valid_context()),
    )
    manager = TraceManager(token="token", url_template=None, enabled=True)
    original = ValueError("business failed")

    with pytest.raises(ValueError) as caught:
        async with manager.run_span("run-1"):
            raise original

    assert caught.value is original
    assert secret not in caplog.text
    assert "_ObservabilityAbort" in caplog.text
