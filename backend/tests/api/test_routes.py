import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Never, Protocol, cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_ai.usage import UsageLimits
from pytest import MonkeyPatch

from app import main
from app.agents.fetch.models import MaterialType, ThinkingLevel
from app.agents.fetch.runner import DEFAULT_FETCH_VALIDATORS, FetchAgentRunner
from app.api import routes
from app.core.config import Settings
from app.core.services import AppServices
from app.main import create_app
from app.runtime.events import RunEvent, RunRecord
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import PydanticFetchRuntime
from app.stores.memory import InMemoryRunStore


def test_agents_are_three_independent_products(client: TestClient) -> None:
    response = client.get("/api/agents")

    assert response.status_code == 200
    assert [(item["id"], item["status"]) for item in response.json()["items"]] == [
        ("fetch", "available"),
        ("analysis", "coming_soon"),
        ("report", "coming_soon"),
    ]
    assert response.json()["model"] == "deepseek-v4-flash"
    assert [item["route"] for item in response.json()["items"]] == [
        "/agents/fetch",
        None,
        None,
    ]


def test_skill_catalog_is_read_only(client: TestClient) -> None:
    response = client.get("/api/agents/fetch/skills")

    assert response.status_code == 200
    assert len(response.json()["items"]) == 6
    assert client.post("/api/agents/fetch/skills", json={}).status_code == 405


def test_skill_catalog_derives_roles_and_materials_without_internal_content(
    client: TestClient,
) -> None:
    items = {item["id"]: item for item in client.get("/api/agents/fetch/skills").json()["items"]}

    assert items["document-type-routing"]["role"] == "intent"
    assert set(items["document-type-routing"]["material_types"]) == {
        material_type.value for material_type in MaterialType
    }
    assert items["account-statement-extraction"]["role"] == "business"
    assert items["account-statement-extraction"]["material_types"] == [
        "Alipay_Statement",
        "Bank_Statement",
        "WeChatPay_Statement",
    ]
    business_materials = {
        material_type
        for item in items.values()
        if item["role"] == "business"
        for material_type in item["material_types"]
    }
    assert "Valueadded_invoice" not in business_materials
    forbidden = {"content", "path", "skill_path", "tool_schema", "tools"}
    assert all(forbidden.isdisjoint(item) for item in items.values())
    assert all(len(item["content_hash"]) == 64 for item in items.values())


def test_example_endpoint_returns_the_same_json(
    client: TestClient,
    project_root: Path,
) -> None:
    expected = json.loads(
        (project_root / "examples/fetch-agent/balance-sheet-input.json").read_text("utf-8")
    )

    assert client.get("/api/examples/fetch/balance-sheet").json() == expected


def test_example_endpoint_reads_a_fresh_object_each_time(
    client: TestClient,
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
) -> None:
    example = tmp_path / "balance-sheet.json"
    example.write_text('[{"version":1}]', encoding="utf-8")
    monkeypatch.setattr(routes, "_EXAMPLE_PATH", example)

    first = client.get("/api/examples/fetch/balance-sheet")
    example.write_text('[{"version":2}]', encoding="utf-8")
    second = client.get("/api/examples/fetch/balance-sheet")

    assert first.json() == [{"version": 1}]
    assert second.json() == [{"version": 2}]


def test_example_read_failure_is_safe(
    client: TestClient,
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
) -> None:
    secret_path = tmp_path / "secret-api-key-file.json"
    monkeypatch.setattr(routes, "_EXAMPLE_PATH", secret_path)

    response = client.get("/api/examples/fetch/balance-sheet")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert str(secret_path) not in response.text
    assert "secret-api-key" not in response.text


def test_example_rejects_non_json_numeric_constants_safely(
    client: TestClient,
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
) -> None:
    example = tmp_path / "non-json-constant.json"
    example.write_text('[{"value":NaN}]', encoding="utf-8")
    monkeypatch.setattr(routes, "_EXAMPLE_PATH", example)

    response = client.get("/api/examples/fetch/balance-sheet")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"


def test_run_endpoint_requires_configured_model(client_without_model: TestClient) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={"message": "提取", "document_payload": [], "thinking_level": "medium"},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


@pytest.mark.parametrize(
    ("model_configured", "pydantic_configured", "runner_configured"),
    [
        (False, True, True),
        (True, False, True),
        (True, True, False),
    ],
)
def test_run_endpoint_requires_all_runtime_services(
    services_factory: Callable[..., AppServices],
    model_configured: bool,
    pydantic_configured: bool,
    runner_configured: bool,
) -> None:
    services = services_factory(
        model_configured=model_configured,
        pydantic_configured=pydantic_configured,
        fetch_runner=(cast(FetchAgentRunner, object()) if runner_configured else None),
    )
    client = TestClient(create_app(services=services))

    response = client.post(
        "/api/agents/fetch/runs",
        json={"message": "提取", "document_payload": [], "thinking_level": "medium"},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


def test_request_validation_happens_before_model_preflight(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={"message": "", "document_payload": []},
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "invalid_document_payload",
            "message": "文档数据格式无效",
            "stage": "run",
        }
    }


class HttpResponse(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...

    def json(self) -> object: ...


def _assert_safe_validation_error(response: HttpResponse, *secrets: str) -> None:
    assert response.status_code == 422
    payload = cast(dict[str, object], response.json())
    assert payload == {
        "error": {
            "code": "invalid_document_payload",
            "message": "文档数据格式无效",
            "stage": "run",
        }
    }
    assert all(secret not in response.text for secret in secrets)
    assert {"detail", "input", "body", "cause"}.isdisjoint(payload)


def test_request_validation_error_never_echoes_body_inputs(
    client_without_model: TestClient,
) -> None:
    message_secret = "MESSAGE-API-KEY-SECRET-" * 220
    document_secret = "DOCUMENT-PAYLOAD-SECRET"
    thinking_secret = "THINKING-SECRET"
    key_secret = "KEY-FIELD-SECRET"

    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": message_secret,
            "document_payload": document_secret,
            "thinking_level": thinking_secret,
            "api_key": key_secret,
        },
    )

    _assert_safe_validation_error(
        response,
        message_secret,
        document_secret,
        thinking_secret,
        key_secret,
    )


def test_non_finite_document_validation_is_safe(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        content=(
            '{"message":"NONFINITE-SECRET","document_payload":[NaN],'
            '"thinking_level":"medium"}'
        ),
        headers={"Content-Type": "application/json"},
    )

    _assert_safe_validation_error(response, "NONFINITE-SECRET", "NaN")


def test_invalid_path_uuid_uses_safe_validation_contract(client: TestClient) -> None:
    secret = "UUID-API-KEY-SECRET"

    response = client.get(f"/api/runs/{secret}")

    _assert_safe_validation_error(response, secret)


def test_run_trace_returns_404_for_unknown_id(client: TestClient) -> None:
    response = client.get("/api/runs/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "run_not_found"


async def test_run_trace_returns_a_public_deep_copy(
    services_factory: Callable[..., AppServices],
) -> None:
    services = services_factory()
    assert isinstance(services.run_store, InMemoryRunStore)
    run_id = uuid4()
    record = RunRecord(
        run_id=run_id,
        conversation_id=uuid4(),
        status="completed",
        started_at=datetime(2026, 8, 1, tzinfo=UTC),
        requested_thinking=ThinkingLevel.MEDIUM,
        effective_thinking="medium",
        model_name="deepseek-test",
        events=[
            RunEvent(
                run_id=run_id,
                event_type="run.completed",
                stage="run",
                status="completed",
                message="处理完成",
            )
        ],
    )
    await services.run_store.create(record)
    client = TestClient(create_app(services=services))

    response = client.get(f"/api/runs/{run_id}")
    record.events.clear()
    stored = await services.run_store.get(run_id)

    assert response.status_code == 200
    assert response.json()["run_id"] == str(run_id)
    assert response.json()["events"][0]["event_type"] == "run.completed"
    assert stored is not None
    assert len(stored.events) == 1
    forbidden = {
        "prompt",
        "document_payload",
        "api_key",
        "deepseek_api_key",
        "thinking_content",
        "skill_content",
    }
    assert forbidden.isdisjoint(response.json())


def test_run_creation_does_not_allow_get(client: TestClient) -> None:
    assert client.get("/api/agents/fetch/runs").status_code == 405


def test_health_reports_fixed_startup_state(client_without_model: TestClient) -> None:
    response = client_without_model.get("/api/health")

    assert response.json() == {
        "status": "ok",
        "model_configured": False,
        "model": "deepseek-v4-flash",
        "skill_count": 6,
        "storage": "memory",
    }


def test_cors_uses_configured_origins_without_credentials(client: TestClient) -> None:
    response = client.options(
        "/api/agents",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers.get("access-control-allow-credentials") is None
    assert set(response.headers["access-control-allow-methods"].split(", ")) == {
        "GET",
        "POST",
        "OPTIONS",
    }


def test_default_lifespan_applies_cors_settings(
    monkeypatch: MonkeyPatch,
) -> None:
    origin = "https://frontend.example.invalid"
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        cors_origins=[origin],
    )

    def settings_factory() -> Settings:
        return settings

    monkeypatch.setattr(main, "Settings", settings_factory)

    with TestClient(main.create_app()) as default_client:
        response = default_client.options(
            "/api/agents",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


class CloseTrackingRuntime:
    def __init__(self) -> None:
        self.close_calls = 0

    async def close(self) -> None:
        self.close_calls += 1


def test_injected_services_are_not_rebuilt_or_closed(
    services_factory: Callable[..., AppServices],
) -> None:
    runtime = CloseTrackingRuntime()
    services = services_factory()
    services.model_runtime = cast(ModelRuntime, runtime)
    app = create_app(services=services)

    with TestClient(app) as active_client:
        assert app.state.services is services
        assert active_client.get("/api/health").status_code == 200

    assert runtime.close_calls == 0


def test_default_builder_uses_required_order_once(
    monkeypatch: MonkeyPatch,
) -> None:
    calls: list[str] = []
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    class FakeSkills:
        def __init__(self, path: Path) -> None:
            assert path.is_absolute()
            calls.append("skills")

        def list_metadata(self) -> tuple[object, ...]:
            class Metadata:
                id = "registered-skill"

            return (Metadata(),)

    class FakeRoutes:
        @classmethod
        def load(cls, path: Path) -> object:
            assert path.is_absolute()
            calls.append("routes")
            return cls()

        def validate_references(
            self,
            *,
            skill_ids: set[str],
            validator_ids: object,
        ) -> None:
            assert skill_ids == {"registered-skill"}
            assert validator_ids is DEFAULT_FETCH_VALIDATORS
            calls.append("references")

    class FakeConversations:
        def __init__(self) -> None:
            calls.append("conversations")

    class FakeRuns:
        def __init__(self) -> None:
            calls.append("runs")

    def settings_factory() -> Settings:
        calls.append("settings")
        return settings

    def configure(_: Settings) -> bool:
        calls.append("observability")
        return False

    def trace_manager(*args: object, **kwargs: object) -> object:
        calls.append("trace")
        return object()

    def model_runtime(_: Settings) -> None:
        calls.append("model")
        return None

    monkeypatch.setattr(main, "Settings", settings_factory)
    monkeypatch.setattr(main, "SkillRegistry", FakeSkills)
    monkeypatch.setattr(main, "FetchRouteTable", FakeRoutes)
    monkeypatch.setattr(main, "InMemoryConversationStore", FakeConversations)
    monkeypatch.setattr(main, "InMemoryRunStore", FakeRuns)
    monkeypatch.setattr(main, "configure_observability", configure)
    monkeypatch.setattr(main, "TraceManager", trace_manager)
    monkeypatch.setattr(main, "create_model_runtime", model_runtime)

    app = main.create_app()
    assert calls == []
    with TestClient(app):
        pass

    assert calls == [
        "settings",
        "skills",
        "routes",
        "references",
        "conversations",
        "runs",
        "observability",
        "trace",
        "model",
    ]


async def test_shutdown_exception_failures_warn_and_continue_without_secrets(
    services_factory: Callable[..., AppServices],
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "shutdown-secret-token"
    close_calls = 0
    flush_calls = 0

    class FailingRuntime:
        async def close(self) -> Never:
            nonlocal close_calls
            close_calls += 1
            raise RuntimeError(secret)

    def fail_flush(*args: object, **kwargs: object) -> Never:
        nonlocal flush_calls
        flush_calls += 1
        raise ValueError(secret)

    services = services_factory()
    services.model_runtime = cast(ModelRuntime, FailingRuntime())
    services.settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        logfire_token=secret,
    )
    monkeypatch.setattr(main.logfire, "force_flush", fail_flush)

    with caplog.at_level(logging.WARNING, logger="app.main"):
        await main._shutdown_default_services(services)  # pyright: ignore[reportPrivateUsage]

    assert close_calls == 1
    assert flush_calls == 1
    assert secret not in caplog.text
    assert "RuntimeError" in caplog.text
    assert "ValueError" in caplog.text


@pytest.mark.parametrize(
    "control_error",
    [
        asyncio.CancelledError("cancel-secret"),
        KeyboardInterrupt("keyboard-secret"),
        SystemExit("system-exit-secret"),
    ],
    ids=["cancelled", "keyboard-interrupt", "system-exit"],
)
async def test_shutdown_rethrows_primary_control_flow_after_remaining_cleanup(
    services_factory: Callable[..., AppServices],
    monkeypatch: MonkeyPatch,
    control_error: BaseException,
) -> None:
    flush_calls = 0

    class ControlFlowRuntime:
        async def close(self) -> Never:
            raise control_error

    def record_flush(*args: object, **kwargs: object) -> None:
        nonlocal flush_calls
        flush_calls += 1

    services = services_factory()
    services.model_runtime = cast(ModelRuntime, ControlFlowRuntime())
    services.settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        logfire_token="configured-token",
    )
    monkeypatch.setattr(main.logfire, "force_flush", record_flush)

    with pytest.raises(type(control_error)) as caught:
        await main._shutdown_default_services(  # pyright: ignore[reportPrivateUsage]
            services
        )

    assert caught.value is control_error
    assert flush_calls == 1


async def test_shutdown_secondary_control_flow_never_replaces_primary(
    services_factory: Callable[..., AppServices],
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    primary = KeyboardInterrupt("PRIMARY-SECRET")
    secondary = SystemExit("SECONDARY-SECRET")

    class ControlFlowRuntime:
        async def close(self) -> Never:
            raise primary

    def fail_flush(*args: object, **kwargs: object) -> Never:
        raise secondary

    services = services_factory()
    services.model_runtime = cast(ModelRuntime, ControlFlowRuntime())
    services.settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        logfire_token="configured-token",
    )
    monkeypatch.setattr(main.logfire, "force_flush", fail_flush)

    with (
        caplog.at_level(logging.WARNING, logger="app.main"),
        pytest.raises(KeyboardInterrupt) as caught,
    ):
        await main._shutdown_default_services(  # pyright: ignore[reportPrivateUsage]
            services
        )

    assert caught.value is primary
    assert "PRIMARY-SECRET" not in caplog.text
    assert "SECONDARY-SECRET" not in caplog.text
    assert "SystemExit" in caplog.text


async def test_shutdown_without_token_never_calls_logfire(
    services_factory: Callable[..., AppServices],
    monkeypatch: MonkeyPatch,
) -> None:
    calls: list[str] = []
    services = services_factory(model_configured=False)
    services.settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    def record_flush(*args: object, **kwargs: object) -> None:
        calls.append("force_flush")

    monkeypatch.setattr(main.logfire, "force_flush", record_flush)

    await main._shutdown_default_services(services)  # pyright: ignore[reportPrivateUsage]

    assert calls == []


async def test_default_builder_wires_real_runtime_metadata_and_limits(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("builder-test-key"),
        deepseek_model="deepseek-builder-test",
        run_request_limit=7,
        run_total_token_limit=11_000,
        run_output_token_limit=2_000,
    )

    class FakeModelRuntime:
        def __init__(self) -> None:
            self.model = object()
            self.model_name = "deepseek-builder-test"

        def effective_thinking(self, level: ThinkingLevel) -> str:
            return level.value

    fake_model_runtime = FakeModelRuntime()
    fake_pydantic_runtime = cast(PydanticFetchRuntime, object())
    fake_runner = cast(FetchAgentRunner, object())
    captured: dict[str, object] = {}

    def create_runtime(_: Settings) -> ModelRuntime:
        return cast(ModelRuntime, fake_model_runtime)

    def create_pydantic_runtime(
        model: object,
        skill_registry: object,
        route_table: object,
    ) -> PydanticFetchRuntime:
        captured["pydantic_model"] = model
        captured["skill_registry"] = skill_registry
        captured["route_table"] = route_table
        return fake_pydantic_runtime

    def create_runner(**kwargs: object) -> FetchAgentRunner:
        captured.update(kwargs)
        return fake_runner

    def configure(_: Settings) -> bool:
        return False

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "configure_observability", configure)
    monkeypatch.setattr(main, "create_model_runtime", create_runtime)
    monkeypatch.setattr(main, "PydanticFetchRuntime", create_pydantic_runtime)
    monkeypatch.setattr(main, "FetchAgentRunner", create_runner)

    services = await main._build_default_services(  # pyright: ignore[reportPrivateUsage]
        settings
    )

    assert services.model_runtime is fake_model_runtime
    assert services.pydantic_runtime is fake_pydantic_runtime
    assert services.fetch_runner is fake_runner
    assert captured["pydantic_model"] is fake_model_runtime.model
    assert captured["runtime"] is fake_pydantic_runtime
    assert captured["validators"] is DEFAULT_FETCH_VALIDATORS
    assert captured["thinking_resolver"] is fake_model_runtime
    assert captured["model_name"] == "deepseek-builder-test"
    limits = captured["usage_limits"]
    assert isinstance(limits, UsageLimits)
    assert limits.request_limit == 7
    assert limits.total_tokens_limit == 11_000
    assert limits.output_tokens_limit == 2_000
    assert len(services.skill_registry.list_metadata()) == 6


class BuildFailure(RuntimeError):
    pass


class RollbackRuntime:
    def __init__(self, *, close_error: BaseException | None = None) -> None:
        self.model = object()
        self.model_name = "rollback-model"
        self.close_error = close_error
        self.close_calls = 0

    def effective_thinking(self, level: ThinkingLevel) -> str:
        return level.value

    async def close(self) -> None:
        self.close_calls += 1
        if self.close_error is not None:
            raise self.close_error


@pytest.mark.parametrize("failing_stage", ["pydantic", "runner", "services"])
def test_default_builder_rolls_back_model_after_later_stage_failure(
    monkeypatch: MonkeyPatch,
    failing_stage: str,
) -> None:
    original = BuildFailure(f"{failing_stage}-SECRET")
    runtime = RollbackRuntime()
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("builder-secret-key"),
    )
    fake_pydantic = cast(PydanticFetchRuntime, object())
    fake_runner = cast(FetchAgentRunner, object())

    def settings_factory() -> Settings:
        return settings

    def create_runtime(_: Settings) -> ModelRuntime:
        return cast(ModelRuntime, runtime)

    def create_pydantic(*args: object, **kwargs: object) -> PydanticFetchRuntime:
        if failing_stage == "pydantic":
            raise original
        return fake_pydantic

    def create_runner(**kwargs: object) -> FetchAgentRunner:
        if failing_stage == "runner":
            raise original
        return fake_runner

    def create_services(**kwargs: object) -> Never:
        raise original

    def configure(_: Settings) -> bool:
        return False

    monkeypatch.setattr(main, "Settings", settings_factory)
    monkeypatch.setattr(main, "configure_observability", configure)
    monkeypatch.setattr(main, "create_model_runtime", create_runtime)
    monkeypatch.setattr(main, "PydanticFetchRuntime", create_pydantic)
    monkeypatch.setattr(main, "FetchAgentRunner", create_runner)
    monkeypatch.setattr(main, "AppServices", create_services)

    with pytest.raises(BuildFailure) as caught, TestClient(main.create_app()):
        pass

    assert caught.value is original
    assert runtime.close_calls == 1


def test_default_builder_cleanup_failures_do_not_replace_build_error(
    monkeypatch: MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "ROLLBACK-CLEANUP-SECRET"
    original = BuildFailure("ORIGINAL-BUILD-SECRET")
    runtime = RollbackRuntime(close_error=RuntimeError(secret))
    flush_calls = 0
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        deepseek_api_key=SecretStr("builder-secret-key"),
        logfire_token=SecretStr("logfire-secret-token"),
    )

    def settings_factory() -> Settings:
        return settings

    def create_runtime(_: Settings) -> ModelRuntime:
        return cast(ModelRuntime, runtime)

    def fail_pydantic(*args: object, **kwargs: object) -> Never:
        raise original

    def configure(_: Settings) -> bool:
        return True

    def fail_flush(*args: object, **kwargs: object) -> Never:
        nonlocal flush_calls
        flush_calls += 1
        raise RuntimeError(secret)

    monkeypatch.setattr(main, "Settings", settings_factory)
    monkeypatch.setattr(main, "configure_observability", configure)
    monkeypatch.setattr(main, "create_model_runtime", create_runtime)
    monkeypatch.setattr(main, "PydanticFetchRuntime", fail_pydantic)
    monkeypatch.setattr(main.logfire, "force_flush", fail_flush)

    with (
        caplog.at_level(logging.WARNING, logger="app.main"),
        pytest.raises(BuildFailure) as caught,
        TestClient(main.create_app()),
    ):
        pass

    assert caught.value is original
    assert runtime.close_calls == 1
    assert flush_calls == 1
    assert secret not in caplog.text
    assert "ORIGINAL-BUILD-SECRET" not in caplog.text
    assert caplog.text.count("RuntimeError") == 2
