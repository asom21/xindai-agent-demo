from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage
from pytest import MonkeyPatch

from app.agents.fetch.models import FetchRunRequest, IntentResult, RouteDecision
from app.agents.fetch.runner import FetchAgentRunner
from app.observability.tracing import TraceHandle, TraceManager
from app.runtime import pydantic_runtime as runtime_module
from app.runtime.events import UsageSnapshot
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import (
    FetchRuntimeProvider,
    FetchRuntimeSnapshot,
    PydanticFetchRuntime,
    RuntimeRunResult,
)
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skill_workspace import SkillWorkspace
from app.runtime.skills import SkillRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore


def test_runtime_uses_direct_intent_instructions_and_one_text_run2_agent(
    monkeypatch: MonkeyPatch,
) -> None:
    backend_root = Path(__file__).resolve().parents[2]
    created: list[dict[str, Any]] = []

    class CapturingAgent:
        def __init__(self, *args: object, **kwargs: Any) -> None:
            del args
            created.append(kwargs)

        def output_validator(self, validator: object) -> object:
            return validator

    monkeypatch.setattr(runtime_module, "Agent", CapturingAgent)

    skill_registry = SkillRegistry(backend_root / "skills" / "fetch")
    PydanticFetchRuntime(
        model=cast(Model, object()),
        skill_registry=skill_registry,
        runtime_registry=SkillRuntimeRegistry(
            backend_root / "skills" / "fetch",
            skill_registry,
        ),
        tool_retries=0,
    )

    intent = next(item for item in created if item["name"] == "fetch_intent_agent")
    text_agents = [item for item in created if item["output_type"] is str]

    assert intent["retries"] == {"tools": 0, "output": 0}
    assert len(text_agents) == 2
    business_agent = next(item for item in text_agents if item["name"] == "fetch_business_agent")
    assert business_agent["retries"] == {"tools": 0, "output": 0}
    assert "capabilities" not in intent
    assert len(business_agent["capabilities"]) == 1


@pytest.mark.asyncio
async def test_runtime_provider_reuses_fingerprint_and_rebuilds_after_disk_edit(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    backend_root = Path(__file__).resolve().parents[2]
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )
    created_fingerprints: list[str] = []

    class FakeRuntime:
        def __init__(self, **kwargs: object) -> None:
            created_fingerprints.append(cast(str, kwargs["snapshot_fingerprint"]))

    monkeypatch.setattr(runtime_module, "PydanticFetchRuntime", FakeRuntime)
    provider = FetchRuntimeProvider(
        model=cast(Model, object()),
        workspace=workspace,
        tool_retries=0,
    )

    first = await provider.get_snapshot()
    unchanged = await provider.get_snapshot()
    skill_file = workspace.active_root / "document-type-routing" / "SKILL.md"
    skill_file.write_text(
        skill_file.read_text(encoding="utf-8") + "\n在线热更新\n",
        encoding="utf-8",
    )
    changed = await provider.get_snapshot()

    assert unchanged is first
    assert changed is not first
    assert created_fingerprints == [first.fingerprint, changed.fingerprint]


@pytest.mark.asyncio
async def test_runner_acquires_one_immutable_runtime_snapshot_per_run() -> None:
    backend_root = Path(__file__).resolve().parents[2]
    registry = SkillRegistry(backend_root / "skills" / "fetch")
    runtime_registry = SkillRuntimeRegistry(
        backend_root / "skills" / "fetch",
        registry,
    )

    class RouteRuntime:
        enabled_business_skill_ids = frozenset[str]()

        async def run_intent(
            self,
            *,
            prompt: str,
            thinking_level: object,
            usage: RunUsage,
            emit: object,
            run_id: UUID | None = None,
        ) -> RuntimeRunResult[RouteDecision]:
            del prompt, thinking_level, emit
            assert run_id is not None
            usage.incr(RunUsage(requests=1))
            return RuntimeRunResult(
                output=RouteDecision(
                    intent=IntentResult(document_type="other", tag="")
                ),
                usage_delta=UsageSnapshot(requests=1),
                loaded_capabilities=set(),
                model_request_count=1,
                raw_output='{"document_type":"other","tag":""}',
            )

        async def run_extraction(self, **kwargs: object) -> RuntimeRunResult[str]:
            usage = cast(RunUsage, kwargs["usage"])
            usage.incr(RunUsage(requests=1))
            return RuntimeRunResult(
                output="当前材料无法归入已支持类型。",
                usage_delta=UsageSnapshot(requests=1),
                loaded_capabilities=set(),
                model_request_count=1,
            )

    snapshot = FetchRuntimeSnapshot(
        fingerprint="a" * 64,
        runtime=cast(PydanticFetchRuntime, RouteRuntime()),
        runtime_registry=runtime_registry,
        skill_registry=registry,
    )

    class Provider:
        calls = 0

        async def get_snapshot(self) -> FetchRuntimeSnapshot:
            self.calls += 1
            return snapshot

    class Thinking:
        def effective_thinking(self, level: object) -> str:
            del level
            return "low"

    class Trace:
        @asynccontextmanager
        async def run_span(self, run_id: str):
            del run_id
            yield TraceHandle(trace_id="1" * 32, span_id="2" * 16, logfire_url=None)

    provider = Provider()
    runner = FetchAgentRunner(
        runtime_provider=cast(FetchRuntimeProvider, provider),
        conversation_store=InMemoryConversationStore(),
        run_store=InMemoryRunStore(),
        trace_manager=cast(TraceManager, Trace()),
        model_name="deepseek-test",
        thinking_resolver=cast(ModelRuntime, Thinking()),
    )

    result = await runner.run(FetchRunRequest(message="你好"), emit=AsyncMock())

    assert result == "当前材料无法归入已支持类型。"
    assert provider.calls == 1
