import json
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from shutil import copytree
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import (
    LoadCapabilityCallPart,
    LoadCapabilityReturnPart,
    ModelMessage,
)
from pydantic_ai.models.function import (
    AgentInfo,
    DeltaThinkingCalls,
    DeltaThinkingPart,
    DeltaToolCall,
    DeltaToolCalls,
    FunctionModel,
)
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.usage import RunUsage, UsageLimits
from pytest import MonkeyPatch

from app.agents.fetch.models import (
    AccountStatementResult,
    FinancialStatementResult,
    MaterialType,
    OtherMaterialResult,
    ThinkingLevel,
)
from app.agents.fetch.router import FetchRoute, FetchRouteTable
from app.runtime.events import RunEvent, UsageSnapshot
from app.runtime.pydantic_runtime import CapabilityLoadError, PydanticFetchRuntime
from app.runtime.skills import SkillRegistry

THINKING_SECRET = "THINKING_CONTENT_MUST_NEVER_LEAK"
THINKING_SIGNATURE_SECRET = "THINKING_SIGNATURE_MUST_NEVER_LEAK"
SKILL_BODY_SECRET = "SKILL_BODY_MUST_NEVER_LEAK"
PROMPT_SECRET = "PROMPT_MUST_NEVER_LEAK"
OUTPUT_SECRET = "MODEL_OUTPUT_MUST_NEVER_LEAK"

KNOWN_SKILL_IDS = {
    "document-type-routing",
    "balance-sheet-extraction",
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "other-material-handling",
}

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = PROJECT_ROOT / "skills" / "fetch"
ROUTE_CONFIG = PROJECT_ROOT / "config" / "fetch-routes.yml"


@dataclass(slots=True)
class EventCollector:
    events: list[RunEvent] = field(default_factory=list[RunEvent])

    async def __call__(self, event: RunEvent) -> None:
        self.events.append(event)


@dataclass(slots=True)
class RuntimeFixture:
    runtime: PydanticFetchRuntime
    route_table: FetchRouteTable
    registry: SkillRegistry
    captured_thinking: list[object]
    model_request_count: list[int]


def _sum_usage_snapshots(snapshots: Sequence[UsageSnapshot]) -> UsageSnapshot:
    return UsageSnapshot(
        requests=sum(snapshot.requests for snapshot in snapshots),
        tool_calls=sum(snapshot.tool_calls for snapshot in snapshots),
        input_tokens=sum(snapshot.input_tokens for snapshot in snapshots),
        output_tokens=sum(snapshot.output_tokens for snapshot in snapshots),
        cache_read_tokens=sum(snapshot.cache_read_tokens for snapshot in snapshots),
        cache_write_tokens=sum(snapshot.cache_write_tokens for snapshot in snapshots),
        total_tokens=sum(snapshot.total_tokens for snapshot in snapshots),
    )


def _loaded_capabilities(messages: Sequence[ModelMessage]) -> set[str]:
    calls: dict[str, str] = {}
    loaded: set[str] = set()
    for message in messages:
        for part in message.parts:
            if isinstance(part, LoadCapabilityCallPart) and part.capability_id is not None:
                calls[part.tool_call_id] = part.capability_id
            elif isinstance(part, LoadCapabilityReturnPart):
                capability_id = calls.get(part.tool_call_id)
                if capability_id is not None:
                    loaded.add(capability_id)
    return loaded


def _catalog_capability_id(instructions: str | None) -> str:
    assert instructions is not None
    catalog_ids = {
        skill_id
        for skill_id in KNOWN_SKILL_IDS
        if f"- {skill_id}:" in instructions or f"- {skill_id}\n" in instructions
    }
    assert len(catalog_ids) == 1
    return catalog_ids.pop()


def _output_payload(capability_id: str) -> dict[str, object]:
    if capability_id == "document-type-routing":
        return {
            "document_type": MaterialType.BALANCE_SHEET.value,
            "tags": [],
            "confidence": 0.99,
            "reason_summary": OUTPUT_SECRET,
        }
    if capability_id in {
        "balance-sheet-extraction",
        "cash-flow-statement-extraction",
        "income-statement-extraction",
    }:
        document_type = {
            "balance-sheet-extraction": MaterialType.BALANCE_SHEET,
            "cash-flow-statement-extraction": MaterialType.CASH_FLOW_STATEMENT,
            "income-statement-extraction": MaterialType.INCOME_STATEMENT,
        }[capability_id]
        return {
            "result_kind": "financial_statement",
            "document_type": document_type.value,
            "report_info": [],
            "periods": [{"report_year": "2025", "fields": []}],
            "confidence_score": 95,
        }
    if capability_id == "account-statement-extraction":
        return {
            "result_kind": "account_statement",
            "document_type": MaterialType.BANK_STATEMENT.value,
            "metadata": [],
            "columns": ["交易日期"],
            "transactions": [],
            "confidence_score": 93,
        }
    if capability_id == "other-material-handling":
        return {
            "result_kind": "other_material",
            "document_type": MaterialType.OTHER.value,
            "tags": [],
            "summary": "其他材料摘要",
            "sections": [],
        }
    raise AssertionError(f"unexpected test capability: {capability_id}")


def _function_model(
    captured_thinking: list[object],
    model_request_count: list[int],
) -> FunctionModel:
    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[DeltaThinkingCalls | DeltaToolCalls]:
        model_request_count[0] += 1
        request_number = model_request_count[0]
        captured_thinking.append(info.model_request_parameters.thinking)

        loaded = _loaded_capabilities(messages)
        if loaded:
            assert len(loaded) == 1
            capability_id = next(iter(loaded))
        else:
            capability_id = _catalog_capability_id(info.instructions)

        yield {
            0: DeltaThinkingPart(
                content=THINKING_SECRET,
                signature=THINKING_SIGNATURE_SECRET,
            )
        }
        if not loaded:
            load_tools = [tool for tool in info.function_tools if tool.name == "load_capability"]
            assert len(load_tools) == 1
            yield {
                1: DeltaToolCall(
                    name="load_capability",
                    json_args=json.dumps({"id": capability_id}),
                    tool_call_id=f"load-{request_number}",
                )
            }
            return

        assert len(info.output_tools) == 1
        yield {
            1: DeltaToolCall(
                name=info.output_tools[0].name,
                json_args=json.dumps(_output_payload(capability_id), ensure_ascii=False),
                tool_call_id=f"output-{request_number}",
            )
        }

    return FunctionModel(
        stream_function=stream_function,
        model_name="task8-function-model",
        profile=ModelProfile(
            supports_json_schema_output=True,
            supports_json_object_output=True,
            supports_thinking=True,
        ),
    )


def _skipping_function_model(model_request_count: list[int]) -> FunctionModel:
    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[DeltaThinkingCalls | DeltaToolCalls]:
        del messages
        model_request_count[0] += 1
        capability_id = _catalog_capability_id(info.instructions)
        yield {
            0: DeltaThinkingPart(
                content=THINKING_SECRET,
                signature=THINKING_SIGNATURE_SECRET,
            )
        }
        assert len(info.output_tools) == 1
        payload = _output_payload(capability_id)
        if capability_id == "balance-sheet-extraction":
            payload["error_message"] = OUTPUT_SECRET
        yield {
            1: DeltaToolCall(
                name=info.output_tools[0].name,
                json_args=json.dumps(payload, ensure_ascii=False),
                tool_call_id=f"output-without-capability-{model_request_count[0]}",
            )
        }

    return FunctionModel(
        stream_function=stream_function,
        model_name="task8-skipping-function-model",
        profile=ModelProfile(
            supports_json_schema_output=True,
            supports_json_object_output=True,
            supports_thinking=True,
        ),
    )


def _parallel_load_and_output_model(model_request_count: list[int]) -> FunctionModel:
    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[DeltaThinkingCalls | DeltaToolCalls]:
        del messages
        model_request_count[0] += 1
        capability_id = _catalog_capability_id(info.instructions)
        assert len(info.output_tools) == 1
        yield {
            0: DeltaThinkingPart(
                content=THINKING_SECRET,
                signature=THINKING_SIGNATURE_SECRET,
            )
        }
        yield {
            1: DeltaToolCall(
                name="load_capability",
                json_args=json.dumps({"id": capability_id}),
                tool_call_id="parallel-load",
            ),
            2: DeltaToolCall(
                name=info.output_tools[0].name,
                json_args=json.dumps(_output_payload(capability_id), ensure_ascii=False),
                tool_call_id="parallel-output",
            ),
        }

    return FunctionModel(
        stream_function=stream_function,
        model_name="task8-parallel-function-model",
        profile=ModelProfile(
            supports_json_schema_output=True,
            supports_json_object_output=True,
            supports_thinking=True,
        ),
    )


@pytest.fixture
def runtime_with_function_model(tmp_path: Path) -> RuntimeFixture:
    skill_root = copytree(SKILL_ROOT, tmp_path / "fetch")
    for skill_file in skill_root.glob("*/SKILL.md"):
        with skill_file.open("a", encoding="utf-8") as file:
            file.write(f"\n\n{SKILL_BODY_SECRET}\n")

    captured_thinking: list[object] = []
    model_request_count = [0]
    registry = SkillRegistry(skill_root)
    route_table = FetchRouteTable.load(ROUTE_CONFIG)
    runtime = PydanticFetchRuntime(
        model=_function_model(captured_thinking, model_request_count),
        skill_registry=registry,
        route_table=route_table,
    )
    return RuntimeFixture(
        runtime=runtime,
        route_table=route_table,
        registry=registry,
        captured_thinking=captured_thinking,
        model_request_count=model_request_count,
    )


async def test_intent_run_loads_only_intent_skill(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    result = await runtime_with_function_model.runtime.run_intent(
        prompt="classify",
        thinking_level=ThinkingLevel.HIGH,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert result.output.document_type is MaterialType.BALANCE_SHEET
    assert result.loaded_capabilities == {"document-type-routing"}
    assert result.model_request_count == 2


async def test_business_run_loads_only_selected_skill(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    route = runtime_with_function_model.route_table.select(MaterialType.BALANCE_SHEET)

    result = await runtime_with_function_model.runtime.run_extraction(
        route=route,
        prompt="extract",
        thinking_level=ThinkingLevel.LOW,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert isinstance(result.output, FinancialStatementResult)
    assert result.loaded_capabilities == {"balance-sheet-extraction"}
    assert result.model_request_count == 2


async def test_intent_rejects_valid_output_when_capability_was_not_loaded(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage()
    collector = EventCollector()
    model_request_count = [0]
    runtime = PydanticFetchRuntime(
        model=_skipping_function_model(model_request_count),
        skill_registry=runtime_with_function_model.registry,
        route_table=runtime_with_function_model.route_table,
    )

    with pytest.raises(CapabilityLoadError) as error:
        await runtime.run_intent(
            prompt=PROMPT_SECRET,
            thinking_level=ThinkingLevel.HIGH,
            usage=usage,
            usage_limits=UsageLimits(request_limit=8),
            emit=collector,
        )

    assert str(error.value) == (
        "required capability was not loaded: document-type-routing"
    )
    assert usage.requests == 1
    assert model_request_count == [1]
    assert [event.event_type for event in collector.events].count(
        "model.request.completed"
    ) == 1
    public_dump = json.dumps(
        [event.model_dump(mode="json", exclude_none=True) for event in collector.events],
        ensure_ascii=False,
    )
    for secret in (
        THINKING_SECRET,
        THINKING_SIGNATURE_SECRET,
        SKILL_BODY_SECRET,
        PROMPT_SECRET,
        OUTPUT_SECRET,
    ):
        assert secret not in public_dump
        assert secret not in str(error.value)


async def test_extraction_rejects_valid_output_when_capability_was_not_loaded(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage()
    model_request_count = [0]
    runtime = PydanticFetchRuntime(
        model=_skipping_function_model(model_request_count),
        skill_registry=runtime_with_function_model.registry,
        route_table=runtime_with_function_model.route_table,
    )

    with pytest.raises(CapabilityLoadError) as error:
        await runtime.run_extraction(
            route=runtime_with_function_model.route_table.select(
                MaterialType.BALANCE_SHEET
            ),
            prompt=PROMPT_SECRET,
            thinking_level=ThinkingLevel.LOW,
            usage=usage,
            usage_limits=UsageLimits(request_limit=8),
            emit=EventCollector(),
        )

    assert str(error.value) == (
        "required capability was not loaded: balance-sheet-extraction"
    )
    assert usage.requests == 1
    assert model_request_count == [1]


async def test_parallel_capability_load_and_output_requires_a_later_model_request(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage(requests=3, input_tokens=10, output_tokens=4)
    collector = EventCollector()
    model_request_count = [0]
    runtime = PydanticFetchRuntime(
        model=_parallel_load_and_output_model(model_request_count),
        skill_registry=runtime_with_function_model.registry,
        route_table=runtime_with_function_model.route_table,
    )

    with pytest.raises(CapabilityLoadError) as error:
        await runtime.run_intent(
            prompt=PROMPT_SECRET,
            thinking_level=ThinkingLevel.HIGH,
            usage=usage,
            usage_limits=UsageLimits(request_limit=8),
            emit=collector,
        )

    assert str(error.value) == (
        "required capability was not loaded: document-type-routing"
    )
    assert model_request_count == [1]
    assert usage.requests == 4
    capability_events = [
        event for event in collector.events if event.event_type == "capability.loaded"
    ]
    assert len(capability_events) == 1
    assert capability_events[0].message == "已加载 document-type-routing"
    public_dump = json.dumps(
        [event.model_dump(mode="json", exclude_none=True) for event in collector.events],
        ensure_ascii=False,
    )
    for secret in (
        THINKING_SECRET,
        THINKING_SIGNATURE_SECRET,
        SKILL_BODY_SECRET,
        PROMPT_SECRET,
        OUTPUT_SECRET,
    ):
        assert secret not in public_dump
        assert secret not in str(error.value)


async def test_same_thinking_level_reaches_both_runs(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage()
    await runtime_with_function_model.runtime.run_intent(
        prompt="classify",
        thinking_level=ThinkingLevel.MEDIUM,
        usage=usage,
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )
    await runtime_with_function_model.runtime.run_extraction(
        route=runtime_with_function_model.route_table.select(MaterialType.BALANCE_SHEET),
        prompt="extract",
        thinking_level=ThinkingLevel.MEDIUM,
        usage=usage,
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert runtime_with_function_model.captured_thinking == [
        "medium",
        "medium",
        "medium",
        "medium",
    ]


async def test_shared_usage_counts_internal_model_requests(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage()
    await runtime_with_function_model.runtime.run_intent(
        prompt="classify",
        thinking_level=ThinkingLevel.OFF,
        usage=usage,
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )
    await runtime_with_function_model.runtime.run_extraction(
        route=runtime_with_function_model.route_table.select(MaterialType.BALANCE_SHEET),
        prompt="extract",
        thinking_level=ThinkingLevel.OFF,
        usage=usage,
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert usage.requests == 4
    assert runtime_with_function_model.model_request_count == [4]


@pytest.mark.parametrize(
    ("material_type", "expected_type"),
    (
        (MaterialType.BALANCE_SHEET, FinancialStatementResult),
        (MaterialType.BANK_STATEMENT, AccountStatementResult),
        (MaterialType.OTHER, OtherMaterialResult),
    ),
)
async def test_each_output_kind_uses_its_exact_output_schema(
    runtime_with_function_model: RuntimeFixture,
    material_type: MaterialType,
    expected_type: type[object],
) -> None:
    result = await runtime_with_function_model.runtime.run_extraction(
        route=runtime_with_function_model.route_table.select(material_type),
        prompt="extract",
        thinking_level=ThinkingLevel.LOW,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert type(result.output) is expected_type


async def test_runtime_caches_one_agent_per_unique_skill_and_runs_each_method_once(
    runtime_with_function_model: RuntimeFixture,
    monkeypatch: MonkeyPatch,
) -> None:
    import app.runtime.pydantic_runtime as runtime_module

    created_names: list[str] = []
    run_names: list[str] = []

    class CountingAgent:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.name = cast(str, kwargs["name"])
            created_names.append(self.name)
            self._agent = Agent(*args, **kwargs)

        async def run(self, *args: Any, **kwargs: Any) -> Any:
            run_names.append(self.name)
            return await self._agent.run(*args, **kwargs)

    monkeypatch.setattr(runtime_module, "Agent", CountingAgent)
    runtime = PydanticFetchRuntime(
        model=_function_model([], [0]),
        skill_registry=runtime_with_function_model.registry,
        route_table=runtime_with_function_model.route_table,
    )

    assert len(created_names) == 6
    assert len(set(created_names)) == 6
    assert sum("account_statement_extraction" in name for name in created_names) == 1

    await runtime.run_intent(
        prompt="classify",
        thinking_level=ThinkingLevel.LOW,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )
    await runtime.run_extraction(
        route=runtime_with_function_model.route_table.select(MaterialType.BANK_STATEMENT),
        prompt="extract",
        thinking_level=ThinkingLevel.LOW,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )

    assert len(run_names) == 2
    assert Counter(run_names).most_common(1)[0][1] == 1


@pytest.mark.parametrize(
    "route",
    (
        FetchRoute(
            skill_id="unknown-skill",
            output_kind="financial_statement",
            validator="balance_sheet",
        ),
        FetchRoute(
            skill_id="balance-sheet-extraction",
            output_kind="account_statement",
            validator="balance_sheet",
        ),
    ),
)
async def test_unknown_or_mismatched_route_fails_before_model_execution(
    runtime_with_function_model: RuntimeFixture,
    route: FetchRoute,
) -> None:
    with pytest.raises(ValueError, match="registered route"):
        await runtime_with_function_model.runtime.run_extraction(
            route=route,
            prompt="extract",
            thinking_level=ThinkingLevel.LOW,
            usage=RunUsage(),
            usage_limits=UsageLimits(request_limit=8),
            emit=AsyncMock(),
        )
    assert runtime_with_function_model.model_request_count == [0]


def test_runtime_defensively_rejects_one_skill_with_multiple_output_kinds() -> None:
    class ConflictingRouteTable:
        intent_skill = "document-type-routing"
        covered_types = {
            MaterialType.BALANCE_SHEET,
            MaterialType.BANK_STATEMENT,
        }

        def select(self, material_type: MaterialType) -> FetchRoute:
            output_kind = (
                "financial_statement"
                if material_type is MaterialType.BALANCE_SHEET
                else "account_statement"
            )
            return FetchRoute(
                skill_id="balance-sheet-extraction",
                output_kind=output_kind,
                validator="balance_sheet",
            )

    with pytest.raises(ValueError, match="multiple output kinds"):
        PydanticFetchRuntime(
            model=_function_model([], [0]),
            skill_registry=SkillRegistry(SKILL_ROOT),
            route_table=cast(FetchRouteTable, ConflictingRouteTable()),
        )

async def test_usage_events_and_public_feedback_are_complete_and_secret_free(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    run_id = uuid4()
    usage = RunUsage()
    collector = EventCollector()

    result = await runtime_with_function_model.runtime.run_intent(
        prompt=PROMPT_SECRET,
        thinking_level=ThinkingLevel.HIGH,
        usage=usage,
        usage_limits=UsageLimits(request_limit=8),
        emit=collector,
        run_id=run_id,
    )

    assert result.usage_delta == UsageSnapshot.from_usage(usage)
    assert result.usage_delta.requests == 2
    assert result.model_request_count == 2
    assert {event.run_id for event in collector.events} == {run_id}

    capability_events = [
        event for event in collector.events if event.event_type == "capability.loaded"
    ]
    assert len(capability_events) == 1
    assert capability_events[0].data is not None
    assert capability_events[0].data.capability_id == "document-type-routing"
    assert capability_events[0].message == "已加载 document-type-routing"

    request_events = [
        event for event in collector.events if event.event_type == "model.request.completed"
    ]
    assert len(request_events) == 2
    assert [event.data.model_request_count for event in request_events if event.data] == [1, 2]
    assert all(event.usage_delta is not None for event in request_events)
    request_usage = [
        cast(UsageSnapshot, event.usage_delta) for event in request_events
    ]
    assert [snapshot.requests for snapshot in request_usage] == [1, 1]
    assert request_usage[0].tool_calls == 1
    assert request_usage[1].tool_calls == 0
    assert request_usage[0].input_tokens > 0
    assert request_usage[1].output_tokens > 0
    assert _sum_usage_snapshots(request_usage) == result.usage_delta

    thinking_events = [
        event
        for event in collector.events
        if event.event_type == "stage.started" and event.message == "模型正在推理"
    ]
    assert len(thinking_events) == 1
    assert thinking_events[0].stage == "intent"

    public_dump = json.dumps(
        [event.model_dump(mode="json", exclude_none=True) for event in collector.events],
        ensure_ascii=False,
    )
    for secret in (
        THINKING_SECRET,
        THINKING_SIGNATURE_SECRET,
        SKILL_BODY_SECRET,
        PROMPT_SECRET,
        OUTPUT_SECRET,
    ):
        assert secret not in public_dump
    assert "instructions" not in public_dump.lower()


async def test_usage_limit_preserves_completed_request_usage_event(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    usage = RunUsage()
    collector = EventCollector()

    with pytest.raises(UsageLimitExceeded):
        await runtime_with_function_model.runtime.run_intent(
            prompt="classify",
            thinking_level=ThinkingLevel.HIGH,
            usage=usage,
            usage_limits=UsageLimits(request_limit=1),
            emit=collector,
        )

    request_events = [
        event for event in collector.events if event.event_type == "model.request.completed"
    ]
    assert len(request_events) == 1
    request_usage = cast(UsageSnapshot, request_events[0].usage_delta)
    assert request_usage.requests == 1
    assert request_usage.tool_calls == 1
    assert request_usage.input_tokens > 0
    assert request_usage.output_tokens > 0
    assert request_usage == UsageSnapshot.from_usage(usage)


async def test_extraction_thinking_feedback_is_deduplicated_per_run(
    runtime_with_function_model: RuntimeFixture,
) -> None:
    collector = EventCollector()
    run_id = UUID("00000000-0000-0000-0000-000000000008")

    await runtime_with_function_model.runtime.run_extraction(
        route=runtime_with_function_model.route_table.select(MaterialType.OTHER),
        prompt="extract",
        thinking_level=ThinkingLevel.MEDIUM,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=collector,
        run_id=run_id,
    )

    thinking_events = [
        event
        for event in collector.events
        if event.event_type == "stage.started" and event.message == "模型正在推理"
    ]
    assert len(thinking_events) == 1
    assert thinking_events[0].stage == "extraction"
    assert thinking_events[0].run_id == run_id
