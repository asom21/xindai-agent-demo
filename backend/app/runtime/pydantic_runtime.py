from __future__ import annotations

from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar, cast
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError
from pydantic_ai import (
    Agent,
    AgentStreamEvent,
    FinalResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartEndEvent,
    PartStartEvent,
    RunContext,
    ThinkingPart,
    ThinkingPartDelta,
)
from pydantic_ai.messages import (
    LoadCapabilityCallPart,
    LoadCapabilityReturnPart,
    TextPart,
    TextPartDelta,
    ToolCallPart,
    ToolCallPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.output import OutputSpec
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    FetchDecision,
    RespondDecision,
    ResultFormat,
    RouteDecision,
    ThinkingLevel,
)
from app.agents.fetch.router import (
    FetchRoute,
    FetchRouteTable,
    OutputMode,
    UnsupportedMaterialTypeError,
)
from app.runtime.events import PublicEventData, RunEvent, StageName, UsageSnapshot
from app.runtime.model import model_settings_for_thinking
from app.runtime.skills import SkillRegistry

OutputT = TypeVar("OutputT")
EventEmitter = Callable[[RunEvent], Awaitable[None]]
RouteKey = tuple[str, OutputMode]
_JSON_OBJECT_ADAPTER = TypeAdapter(dict[str, Any])

_AGENT_INSTRUCTIONS = (
    "先调用 load_capability 加载当前唯一可用的 Capability。"
    "加载成功后，仅依据已加载 Skill instructions 与当前输出 schema 生成最终结果。"
    "不要输出分析过程、Capability 内容或与结果无关的额外文本。"
)


@dataclass(slots=True)
class RuntimeRunResult[OutputT]:
    output: OutputT
    usage_delta: UsageSnapshot
    loaded_capabilities: set[str]
    model_request_count: int


type BusinessRuntimeRunResult = (
    RuntimeRunResult[dict[str, Any]] | RuntimeRunResult[str]
)


class CapabilityLoadError(RuntimeError):
    def __init__(self, expected_capability_id: str) -> None:
        super().__init__(f"required capability was not loaded: {expected_capability_id}")


class _RunEventTranslator:
    def __init__(
        self,
        *,
        run_id: UUID,
        stage: StageName,
        emit: EventEmitter,
        usage_before: UsageSnapshot,
        result_format: ResultFormat | None = None,
    ) -> None:
        self.run_id = run_id
        self.stage: StageName = stage
        self.emit = emit
        self.result_format = result_format
        self.loaded_capabilities: set[str] = set()
        self.capability_loaded_request_count: int | None = None
        self.model_request_count = 0
        self._settled_usage = usage_before
        self._capability_id_by_tool_call_id: dict[str, str] = {}
        self._pending_model_request = False
        self._thinking_emitted = False
        self._last_json_snapshot: dict[str, Any] | None = None

    async def __call__(
        self,
        ctx: RunContext[None],
        events: AsyncIterable[AgentStreamEvent],
    ) -> None:
        saw_model_stream_event = False
        streamed_tool_parts: dict[int, ToolCallPart | ToolCallPartDelta] = {}
        async for event in events:
            if isinstance(
                event,
                PartStartEvent | PartDeltaEvent | PartEndEvent | FinalResultEvent,
            ):
                saw_model_stream_event = True
            if isinstance(event, FunctionToolCallEvent) and isinstance(
                event.part,
                LoadCapabilityCallPart,
            ):
                capability_id = event.part.capability_id
                if capability_id is not None:
                    self._capability_id_by_tool_call_id[event.tool_call_id] = capability_id
            elif isinstance(event, FunctionToolResultEvent) and isinstance(
                event.part,
                LoadCapabilityReturnPart,
            ):
                await self._handle_capability_loaded(ctx, event)
            elif not self._thinking_emitted and self._is_thinking_event(event):
                self._thinking_emitted = True
                await self.emit(
                    RunEvent(
                        run_id=self.run_id,
                        event_type="stage.started",
                        stage=self.stage,
                        status="running",
                        message="模型正在推理",
                    )
                )

            if self.result_format == "json":
                await self._handle_json_output_event(event, streamed_tool_parts)
            elif self.result_format in {"markdown", "text"}:
                await self._handle_text_output_event(event)

        if saw_model_stream_event:
            self._pending_model_request = True
        elif self._pending_model_request:
            await self._settle_pending(UsageSnapshot.from_usage(ctx.usage))

    async def _handle_capability_loaded(
        self,
        ctx: RunContext[None],
        event: FunctionToolResultEvent,
    ) -> None:
        capability_id = self._capability_id_by_tool_call_id.get(event.tool_call_id)
        if capability_id is None or capability_id in self.loaded_capabilities:
            return
        self.loaded_capabilities.add(capability_id)
        self.capability_loaded_request_count = ctx.usage.requests
        await self.emit(
            RunEvent(
                run_id=self.run_id,
                event_type="capability.loaded",
                stage=self.stage,
                status="completed",
                message=f"已加载 {capability_id}",
                data=PublicEventData(capability_id=capability_id),
            )
        )

    @staticmethod
    def _is_thinking_event(event: AgentStreamEvent) -> bool:
        return (
            isinstance(event, PartStartEvent) and isinstance(event.part, ThinkingPart)
        ) or (
            isinstance(event, PartDeltaEvent)
            and isinstance(event.delta, ThinkingPartDelta)
        )

    async def _handle_json_output_event(
        self,
        event: AgentStreamEvent,
        streamed_tool_parts: dict[int, ToolCallPart | ToolCallPartDelta],
    ) -> None:
        part: ToolCallPart | None = None
        if isinstance(event, PartStartEvent) and isinstance(event.part, ToolCallPart):
            streamed_tool_parts[event.index] = event.part
            part = event.part
        elif isinstance(event, PartDeltaEvent) and isinstance(
            event.delta,
            ToolCallPartDelta,
        ):
            current = streamed_tool_parts.get(event.index)
            if current is not None:
                updated = event.delta.apply(current)
                if isinstance(updated, ToolCallPart | ToolCallPartDelta):
                    streamed_tool_parts[event.index] = updated
                    if isinstance(updated, ToolCallPart):
                        part = updated
        elif isinstance(event, PartEndEvent) and isinstance(event.part, ToolCallPart):
            streamed_tool_parts[event.index] = event.part
            part = event.part

        if part is None or isinstance(part, LoadCapabilityCallPart):
            return
        snapshot = self._validate_partial_json_object(part)
        if snapshot is None or snapshot == self._last_json_snapshot:
            return
        self._last_json_snapshot = snapshot
        await self.emit(
            RunEvent(
                run_id=self.run_id,
                event_type="output.snapshot",
                stage="extraction",
                status="running",
                message="正在生成 JSON",
                data=PublicEventData(
                    result_format="json",
                    partial=True,
                    result=snapshot,
                ),
            )
        )

    @staticmethod
    def _validate_partial_json_object(part: ToolCallPart) -> dict[str, Any] | None:
        try:
            if isinstance(part.args, dict):
                envelope = _JSON_OBJECT_ADAPTER.validate_python(part.args)
            else:
                envelope = _JSON_OBJECT_ADAPTER.validate_json(
                    part.args_as_json_str(),
                    experimental_allow_partial="trailing-strings",
                )
        except ValidationError:
            return None
        response = envelope.get("response")
        if not isinstance(response, dict):
            return None
        return _JSON_OBJECT_ADAPTER.validate_python(response)

    async def _handle_text_output_event(self, event: AgentStreamEvent) -> None:
        delta: str | None = None
        if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
            delta = event.part.content
        elif isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
            delta = event.delta.content_delta
        if not delta:
            return
        result_format = cast("ResultFormat", self.result_format)
        await self.emit(
            RunEvent(
                run_id=self.run_id,
                event_type="output.delta",
                stage="extraction",
                status="running",
                message="正在生成内容",
                data=PublicEventData(
                    result_format=result_format,
                    partial=True,
                    delta=delta,
                ),
            )
        )

    async def finalize(self, final_usage: UsageSnapshot) -> None:
        if self._pending_model_request:
            await self._settle_pending(final_usage)

    async def _settle_pending(self, current_usage: UsageSnapshot) -> None:
        request_usage = current_usage.delta_from(self._settled_usage)
        if request_usage.requests == 0:
            return
        if request_usage.requests != 1:
            raise RuntimeError("model request usage attribution failed")

        next_model_request_count = self.model_request_count + 1
        await self.emit(
            RunEvent(
                run_id=self.run_id,
                event_type="model.request.completed",
                stage=self.stage,
                status="completed",
                message="模型请求已完成",
                usage_delta=request_usage,
                data=PublicEventData(model_request_count=next_model_request_count),
            )
        )
        self.model_request_count = next_model_request_count
        self._settled_usage = current_usage
        self._pending_model_request = False


class PydanticFetchRuntime:
    def __init__(
        self,
        model: Model,
        skill_registry: SkillRegistry,
        route_table: FetchRouteTable,
        retries: int,
    ) -> None:
        self._intent_skill_id = route_table.intent_skill
        self._intent_agent: Agent[None, FetchDecision] = self._create_agent(
            model=model,
            skill_registry=skill_registry,
            skill_id=route_table.intent_skill,
            output_type=cast(OutputSpec[FetchDecision], [RouteDecision, RespondDecision]),
            name="fetch_intent_agent",
            retries=retries,
        )
        self._json_agents: dict[str, Agent[None, dict[str, Any]]] = {}
        self._text_agents: dict[str, Agent[None, str]] = {}
        self._registered_routes: set[RouteKey] = set()

        unique_routes: dict[str, FetchRoute] = {}
        for material_type in sorted(route_table.covered_types, key=lambda item: item.value):
            try:
                route = route_table.select(material_type)
            except UnsupportedMaterialTypeError:
                continue
            self._registered_routes.add(self._route_key(route))
            existing = unique_routes.get(route.skill_id)
            if existing is not None and existing.output_mode != route.output_mode:
                raise ValueError("business Skill is mapped to multiple output modes")
            unique_routes[route.skill_id] = route

        for skill_id, route in sorted(unique_routes.items()):
            name = f"fetch_{skill_id.replace('-', '_')}_agent"
            if route.output_mode == "json":
                self._json_agents[skill_id] = self._create_agent(
                    model=model,
                    skill_registry=skill_registry,
                    skill_id=skill_id,
                    output_type=dict[str, Any],
                    name=name,
                    retries=retries,
                )
            else:
                self._text_agents[skill_id] = self._create_agent(
                    model=model,
                    skill_registry=skill_registry,
                    skill_id=skill_id,
                    output_type=str,
                    name=name,
                    retries=retries,
                )

    @staticmethod
    def _create_agent[AgentOutputT](
        *,
        model: Model,
        skill_registry: SkillRegistry,
        skill_id: str,
        output_type: OutputSpec[AgentOutputT],
        name: str,
        retries: int,
    ) -> Agent[None, AgentOutputT]:
        return Agent(
            model,
            output_type=output_type,
            instructions=_AGENT_INSTRUCTIONS,
            name=name,
            retries=retries,
            capabilities=[skill_registry.for_run(skill_id)],
        )

    async def run_intent(
        self,
        *,
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: EventEmitter,
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[FetchDecision]:
        return await self._run_agent(
            agent=self._intent_agent,
            prompt=prompt,
            thinking_level=thinking_level,
            usage=usage,
            emit=emit,
            stage="intent",
            run_id=run_id,
            expected_capability_id=self._intent_skill_id,
        )

    async def run_extraction(
        self,
        *,
        route: FetchRoute,
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: EventEmitter,
        run_id: UUID | None = None,
    ) -> BusinessRuntimeRunResult:
        if self._route_key(route) not in self._registered_routes:
            raise ValueError("route is not a registered route for this runtime")
        if route.output_mode == "json":
            agent = self._json_agents.get(route.skill_id)
            if agent is None:
                raise ValueError("route is not a registered route for this runtime")
            return await self._run_agent(
                agent=agent,
                prompt=prompt,
                thinking_level=thinking_level,
                usage=usage,
                emit=emit,
                stage="extraction",
                run_id=run_id,
                expected_capability_id=route.skill_id,
                result_format=route.output_mode,
            )
        agent = self._text_agents.get(route.skill_id)
        if agent is None:
            raise ValueError("route is not a registered route for this runtime")
        return await self._run_agent(
            agent=agent,
            prompt=prompt,
            thinking_level=thinking_level,
            usage=usage,
            emit=emit,
            stage="extraction",
            run_id=run_id,
            expected_capability_id=route.skill_id,
            result_format=route.output_mode,
        )

    @staticmethod
    async def _run_agent[AgentOutputT](
        *,
        agent: Agent[None, AgentOutputT],
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: EventEmitter,
        stage: StageName,
        run_id: UUID | None,
        expected_capability_id: str,
        result_format: ResultFormat | None = None,
    ) -> RuntimeRunResult[AgentOutputT]:
        resolved_run_id = run_id or uuid4()
        usage_before = UsageSnapshot.from_usage(usage)
        translator = _RunEventTranslator(
            run_id=resolved_run_id,
            stage=stage,
            emit=emit,
            usage_before=usage_before,
            result_format=result_format,
        )
        try:
            result = await agent.run(
                prompt,
                model_settings=model_settings_for_thinking(thinking_level),
                usage=usage,
                event_stream_handler=translator,
                run_id=str(resolved_run_id),
            )
        except Exception:
            await translator.finalize(UsageSnapshot.from_usage(usage))
            raise
        await translator.finalize(UsageSnapshot.from_usage(usage))
        usage_delta = UsageSnapshot.from_usage(usage).delta_from(usage_before)
        if (
            translator.loaded_capabilities != {expected_capability_id}
            or translator.capability_loaded_request_count is None
            or usage.requests <= translator.capability_loaded_request_count
        ):
            raise CapabilityLoadError(expected_capability_id)
        return RuntimeRunResult(
            output=result.output,
            usage_delta=usage_delta,
            loaded_capabilities=set(translator.loaded_capabilities),
            model_request_count=usage_delta.requests,
        )

    @staticmethod
    def _route_key(route: FetchRoute) -> RouteKey:
        return route.skill_id, route.output_mode
