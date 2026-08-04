from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from app.agents.fetch.runner import FetchAgentRunner
from app.agents.registry import AgentRegistry
from app.core.config import Settings
from app.core.services import AppServices
from app.main import create_app
from app.observability.tracing import TraceManager
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import PydanticFetchRuntime
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skills import SkillRegistry
from app.runtime.test_cases import TestCaseRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore


@pytest.fixture
def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


@pytest.fixture
def backend_root(project_root: Path) -> Path:
    return project_root / "backend"


@pytest.fixture
def services_factory(
    backend_root: Path,
) -> Callable[..., AppServices]:
    default_runner = cast(FetchAgentRunner, object())

    def build(
        *,
        fetch_runner: FetchAgentRunner | None = default_runner,
        model_configured: bool = True,
        pydantic_configured: bool = True,
    ) -> AppServices:
        settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
        skill_registry = SkillRegistry(backend_root / "skills" / "fetch")
        return AppServices(
            settings=settings,
            registry=AgentRegistry(startup_model=settings.deepseek_model),
            skill_registry=skill_registry,
            test_case_registry=TestCaseRegistry(
                backend_root.parent / "examples" / "fetch-agent" / "test-cases"
            ),
            runtime_registry=SkillRuntimeRegistry(
                backend_root / "skills" / "fetch",
                skill_registry,
            ),
            conversation_store=InMemoryConversationStore(),
            run_store=InMemoryRunStore(),
            trace_manager=TraceManager(None, None, enabled=False),
            model_runtime=(
                cast(ModelRuntime, object()) if model_configured else None
            ),
            pydantic_runtime=(
                cast(PydanticFetchRuntime, object()) if pydantic_configured else None
            ),
            fetch_runner=fetch_runner,
        )

    return build


@pytest.fixture
def client(services_factory: Callable[..., AppServices]) -> TestClient:
    return TestClient(create_app(services=services_factory()))


@pytest.fixture
def client_without_model(services_factory: Callable[..., AppServices]) -> TestClient:
    return TestClient(
        create_app(
            services=services_factory(
                fetch_runner=None,
                model_configured=False,
                pydantic_configured=False,
            )
        )
    )
