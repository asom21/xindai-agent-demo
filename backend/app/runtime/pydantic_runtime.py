from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, TypeVar, cast
from uuid import UUID, uuid4

from pydantic_ai import (
    Agent,
    AgentStreamEvent,
    FinalResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    RunContext,
)
from pydantic_ai.messages import (
    FinishReason,
    LoadCapabilityCallPart,
    LoadCapabilityReturnPart,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    FetchDecision,
    IntentOutputValidationError,
    ResultFormat,
    ThinkingLevel,
    parse_intent_output,
)
from app.runtime.events import PublicEventData, RunEvent, StageName, UsageSnapshot
from app.runtime.model import model_settings_for_intent, model_settings_for_thinking
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skill_workspace import SkillWorkspace
from app.runtime.skills import SkillRegistry

OutputT = TypeVar("OutputT")
EventEmitter = Callable[[RunEvent], Awaitable[None]]

_RUN2_INSTRUCTIONS = (
    "根据 routing_result 中的材料类型，结合当前可用 Capability 的 ID 和 description "
    "选择最匹配的一个业务 Skill。匹配时必须调用一次 load_capability 加载该 Skill，"
    "并严格依据加载后的完整 instructions 处理 document。不得加载多个 Capability。"
    "没有匹配业务 Skill 时，不调用 load_capability，直接返回已识别但暂不支持的自然语言结果。"
    "最终输出始终是原始字符串，不要添加平台级包装。"
)


@dataclass(slots=True)
class RuntimeRunResult[OutputT]:
    output: OutputT
    usage_delta: UsageSnapshot
    loaded_capabilities: set[str]
    model_request_count: int
    raw_output: str | None = None
    finish_reason: FinishReason | None = None


type BusinessRuntimeRunResult = RuntimeRunResult[str]


class CapabilityLoadError(RuntimeError):
    def __init__(self, expected_capability_id: str) -> None:
        super().__init__(f"required capability was not loaded: {expected_capability_id}")


class SkillSelectionError(RuntimeError):
    """Raised when Run2 loads more than one business Skill."""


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

    async def __call__(
        self,
        ctx: RunContext[None],
        events: AsyncIterable[AgentStreamEvent],
    ) -> None:
        saw_model_stream_event = False
        async for event in events:
            if isinstance(
                event,
                PartStartEvent | PartDeltaEvent | FinalResultEvent,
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
            if self.result_format == "text":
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
        runtime_registry: SkillRuntimeRegistry,
        tool_retries: int,
        snapshot_fingerprint: str | None = None,
    ) -> None:
        self.snapshot_fingerprint = snapshot_fingerprint
        self._intent_skill_id = skill_registry.intent_skill_id
        if runtime_registry.intent_skill_id != self._intent_skill_id:
            raise ValueError("intent Skill snapshot is inconsistent")
        self._business_skill_ids = frozenset(skill_registry.enabled_business_skill_ids)
        self._intent_agent: Agent[None, str] = Agent(
            model,
            output_type=str,
            instructions=skill_registry.instructions(self._intent_skill_id),
            name="fetch_intent_agent",
            retries={"tools": tool_retries, "output": 0},
        )
        self._extraction_agent: Agent[None, str] = Agent(
            model,
            output_type=str,
            instructions=_RUN2_INSTRUCTIONS,
            name="fetch_business_agent",
            retries={"tools": tool_retries, "output": 0},
            capabilities=[skill_registry.enabled_business_capabilities()],
        )

    @property
    def enabled_business_skill_ids(self) -> frozenset[str]:
        return self._business_skill_ids

    async def run_intent(
        self,
        *,
        prompt: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: EventEmitter,
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[FetchDecision]:
        raw_result = await self._run_agent(
            agent=self._intent_agent,
            prompt=prompt,
            thinking_level=thinking_level,
            usage=usage,
            emit=emit,
            stage="intent",
            run_id=run_id,
            capability_policy="none",
            model_settings=model_settings_for_intent(thinking_level),
        )
        if raw_result.finish_reason == "length":
            raise IntentOutputValidationError(
                "intent_output_truncated",
                "intent output reached the model length limit",
            )
        return RuntimeRunResult(
            output=parse_intent_output(raw_result.output),
            usage_delta=raw_result.usage_delta,
            loaded_capabilities=raw_result.loaded_capabilities,
            model_request_count=raw_result.model_request_count,
            raw_output=raw_result.output,
            finish_reason=raw_result.finish_reason,
        )

    async def run_extraction(
        self,
        *,
        routing_result: str,
        document: str,
        thinking_level: ThinkingLevel,
        usage: RunUsage,
        emit: EventEmitter,
        run_id: UUID | None = None,
    ) -> RuntimeRunResult[str]:
        prompt = (
            "<routing_result>\n"
            f"{routing_result}\n"
            "</routing_result>\n\n"
            "<document>\n"
            f"{document}\n"
            "</document>"
        )
        return await self._run_agent(
            agent=self._extraction_agent,
            prompt=prompt,
            thinking_level=thinking_level,
            usage=usage,
            emit=emit,
            stage="extraction",
            run_id=run_id,
            capability_policy="zero_or_one",
            result_format="text",
            model_settings=model_settings_for_thinking(thinking_level),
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
        capability_policy: Literal["none", "zero_or_one"],
        model_settings: ModelSettings,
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
        await emit(
            RunEvent(
                run_id=resolved_run_id,
                event_type="stage.started",
                stage=stage,
                status="running",
                message="意图识别中" if stage == "intent" else "结构化提取中",
            )
        )
        try:
            result = await agent.run(
                prompt,
                model_settings=model_settings,
                usage=usage,
                event_stream_handler=translator,
                run_id=str(resolved_run_id),
            )
        except Exception:
            await translator.finalize(UsageSnapshot.from_usage(usage))
            raise
        await translator.finalize(UsageSnapshot.from_usage(usage))
        usage_delta = UsageSnapshot.from_usage(usage).delta_from(usage_before)
        if capability_policy == "none" and translator.loaded_capabilities:
            raise SkillSelectionError("Run1 must not load a Capability")
        if capability_policy == "zero_or_one" and len(translator.loaded_capabilities) > 1:
            raise SkillSelectionError("Run2 must not load multiple business Skills")
        return RuntimeRunResult(
            output=result.output,
            usage_delta=usage_delta,
            loaded_capabilities=set(translator.loaded_capabilities),
            model_request_count=usage_delta.requests,
            finish_reason=result.response.finish_reason,
        )



@dataclass(frozen=True, slots=True)
class FetchRuntimeSnapshot:
    fingerprint: str
    runtime: PydanticFetchRuntime
    runtime_registry: SkillRuntimeRegistry
    skill_registry: SkillRegistry


class FetchRuntimeProvider:
    """Builds one immutable Pydantic runtime per active Skill fingerprint."""

    def __init__(
        self,
        *,
        model: Model,
        workspace: SkillWorkspace,
        tool_retries: int,
    ) -> None:
        self._model = model
        self._workspace = workspace
        self._tool_retries = tool_retries
        self._lock = asyncio.Lock()
        self._snapshot: FetchRuntimeSnapshot | None = None

    async def get_snapshot(self) -> FetchRuntimeSnapshot:
        workspace_snapshot = await self._workspace.get_snapshot()
        if (
            self._snapshot is not None
            and self._snapshot.fingerprint == workspace_snapshot.fingerprint
        ):
            return self._snapshot
        async with self._lock:
            workspace_snapshot = await self._workspace.get_snapshot()
            if (
                self._snapshot is not None
                and self._snapshot.fingerprint == workspace_snapshot.fingerprint
            ):
                return self._snapshot
            runtime = PydanticFetchRuntime(
                model=self._model,
                skill_registry=workspace_snapshot.skill_registry,
                runtime_registry=workspace_snapshot.runtime_registry,
                tool_retries=self._tool_retries,
                snapshot_fingerprint=workspace_snapshot.fingerprint,
            )
            self._snapshot = FetchRuntimeSnapshot(
                fingerprint=workspace_snapshot.fingerprint,
                runtime=runtime,
                runtime_registry=workspace_snapshot.runtime_registry,
                skill_registry=workspace_snapshot.skill_registry,
            )
            return self._snapshot
