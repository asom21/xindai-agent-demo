from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import HttpUrl
from pydantic_ai.exceptions import (
    ContentFilterError,
    IncompleteToolCall,
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
)
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    FetchDecision,
    FetchResult,
    FetchRunRequest,
    IntentOutputValidationError,
    ResultFormat,
    ThinkingLevel,
)
from app.core.errors import (
    AppError,
    ClientDisconnectedError,
    ExtractionRunFailedError,
    IntentOutputError,
    IntentRunFailedError,
    InternalError,
    ModelFailureCode,
    ModelFailureError,
    ModelServiceRequestError,
    SkillSelectionFailedError,
)
from app.observability.tracing import TraceManager
from app.runtime.events import (
    PublicEventData,
    PublicWarning,
    RunEvent,
    RunRecord,
    RunStageName,
    StageSnapshot,
    UsageSnapshot,
)
from app.runtime.model import EffectiveThinking
from app.runtime.pydantic_runtime import (
    BusinessRuntimeRunResult,
    FetchRuntimeSnapshot,
    PydanticFetchRuntime,
    RuntimeRunResult,
    SkillSelectionError,
)
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.stores.memory import ConversationStore, RunStore

_LOGGER = logging.getLogger(__name__)

type ExternalEmitter = Callable[[RunEvent], Awaitable[None] | None]
type _PersistenceState = Literal["persisted", "absent", "unknown"]

class EffectiveThinkingResolver(Protocol):
    def effective_thinking(
        self,
        level: ThinkingLevel,
    ) -> EffectiveThinking | None: ...


class _RuntimeMetadata(Protocol):
    usage_delta: UsageSnapshot
    loaded_capabilities: set[str]
    model_request_count: int


class RuntimeSnapshotProvider(Protocol):
    async def get_snapshot(self) -> FetchRuntimeSnapshot: ...


@dataclass(slots=True)
class FetchRunProgress:
    usage: RunUsage = field(default_factory=RunUsage)
    run_count: int = 0

    def start_run(self) -> None:
        self.run_count += 1

    def usage_snapshot(self) -> UsageSnapshot:
        return UsageSnapshot.from_usage(self.usage)


class _RunStoreFailure(RuntimeError):
    pass


class _RunStoreReconciliationFailure(_RunStoreFailure):
    def __init__(
        self,
        cancellation: asyncio.CancelledError | None = None,
    ) -> None:
        super().__init__()
        self.cancellation = cancellation


class _PersistedAppendCancellation(RuntimeError):
    def __init__(self, cancellation: asyncio.CancelledError) -> None:
        super().__init__()
        self.cancellation = cancellation


class _ExternalEmitFailure(RuntimeError):
    pass


def _duration_ms(started_at: float) -> float:
    return max((perf_counter() - started_at) * 1_000, 0.0)


def _add_usage(first: UsageSnapshot, second: UsageSnapshot) -> UsageSnapshot:
    return UsageSnapshot(
        requests=first.requests + second.requests,
        tool_calls=first.tool_calls + second.tool_calls,
        input_tokens=first.input_tokens + second.input_tokens,
        output_tokens=first.output_tokens + second.output_tokens,
        cache_read_tokens=first.cache_read_tokens + second.cache_read_tokens,
        cache_write_tokens=first.cache_write_tokens + second.cache_write_tokens,
        total_tokens=first.total_tokens + second.total_tokens,
    )


class FetchAgentRunner:
    """Owns the fetch Agent's deterministic intent-then-extraction lifecycle."""

    def __init__(
        self,
        *,
        runtime: PydanticFetchRuntime | None = None,
        runtime_registry: SkillRuntimeRegistry | None = None,
        runtime_provider: RuntimeSnapshotProvider | None = None,
        conversation_store: ConversationStore,
        run_store: RunStore,
        trace_manager: TraceManager,
        model_name: str,
        thinking_resolver: EffectiveThinkingResolver,
    ) -> None:
        if runtime_provider is None and (runtime is None or runtime_registry is None):
            raise ValueError(
                "static runtime and runtime registry are required without a provider"
            )
        if runtime_provider is not None and (
            runtime is not None or runtime_registry is not None
        ):
            raise ValueError("runtime provider cannot be combined with a static runtime")
        self._runtime = runtime
        self._runtime_registry = runtime_registry
        self._runtime_provider = runtime_provider
        self._conversation_store = conversation_store
        self._run_store = run_store
        self._trace_manager = trace_manager
        self._model_name = model_name
        self._thinking_resolver = thinking_resolver

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: ExternalEmitter,
        progress: FetchRunProgress | None = None,
    ) -> FetchResult:
        run_id = uuid4()
        run_started_at = perf_counter()
        progress = progress or FetchRunProgress()
        current_stage: RunStageName = "run"
        record: RunRecord | None = None
        completion_persisted = False

        try:
            runtime, _runtime_registry = await self._runtime_snapshot()
            effective_thinking = self._thinking_resolver.effective_thinking(
                request.thinking_level
            )
            conversation = await self._conversation_store.get_or_create(
                request.conversation_id
            )
            record = RunRecord(
                run_id=run_id,
                conversation_id=conversation.id,
                status="running",
                requested_thinking=request.thinking_level,
                effective_thinking=effective_thinking,
                model_name=self._model_name,
            )
            await self._create_record(record)
            await self._conversation_store.append_turn(
                conversation.id,
                user_message=request.message,
                run_id=run_id,
            )

            prompt = self._build_prompt(request)
            async with self._trace_manager.run_span(str(run_id)) as trace:
                record.trace_id = trace.trace_id
                record.span_id = trace.span_id
                record.logfire_url = self._safe_logfire_url(trace.logfire_url)

                async def complete(
                    result: FetchResult,
                    *,
                    result_format: ResultFormat,
                    warnings: list[PublicWarning] | None = None,
                ) -> FetchResult:
                    nonlocal completion_persisted, current_stage
                    record.status = "completed"
                    record.duration_ms = _duration_ms(run_started_at)
                    record.usage = progress.usage_snapshot()
                    current_stage = "run"
                    completed = RunEvent(
                        run_id=run_id,
                        event_type="run.completed",
                        stage="run",
                        status="completed",
                        message="处理完成",
                        usage_delta=record.usage,
                        data=PublicEventData(
                            trace_available=True,
                            conversation_id=conversation.id,
                            model=self._model_name,
                            requested_thinking=request.thinking_level,
                            effective_thinking=effective_thinking,
                            model_request_count=progress.usage.requests,
                            run_count=progress.run_count,
                            duration_ms=record.duration_ms,
                            result_format=result_format,
                            result=result,
                            warnings=warnings,
                        ),
                    )
                    try:
                        completed_update_cancellation = await self._update_completed_record(
                            record
                        )
                    except _RunStoreReconciliationFailure as reconciliation_failure:
                        completion_persisted = True
                        if reconciliation_failure.cancellation is not None:
                            raise reconciliation_failure.cancellation from None
                        raise InternalError(stage="run") from None
                    try:
                        await self._append_event(completed)
                    except _RunStoreReconciliationFailure as reconciliation_failure:
                        completion_persisted = True
                        if reconciliation_failure.cancellation is not None:
                            raise reconciliation_failure.cancellation from None
                        raise InternalError(stage="run") from None
                    except _PersistedAppendCancellation as persisted_cancellation:
                        completion_persisted = True
                        raise persisted_cancellation.cancellation from None
                    completion_persisted = True
                    if completed_update_cancellation is not None:
                        raise completed_update_cancellation from None
                    await self._emit_external(emit, completed)
                    return result

                await self._emit(
                    RunEvent(
                        run_id=run_id,
                        event_type="run.started",
                        stage="run",
                        status="running",
                        message="正在执行意图识别",
                        data=PublicEventData(
                            trace_available=True,
                            conversation_id=conversation.id,
                            model=self._model_name,
                            requested_thinking=request.thinking_level,
                            effective_thinking=effective_thinking,
                        ),
                    ),
                    emit,
                )

                current_stage = "intent"
                decision_run = await self._run_intent(
                    runtime=runtime,
                    record=record,
                    prompt=prompt,
                    request=request,
                    progress=progress,
                    emit=emit,
                )
                decision = decision_run.output
                record.decision = decision
                record.intent = decision.intent
                await self._update_record(record)
                await self._emit(
                    RunEvent(
                        run_id=run_id,
                        event_type="decision.completed",
                        stage="intent",
                        status="completed",
                        message="意图识别已完成",
                        data=PublicEventData(decision=decision),
                    ),
                    emit,
                )
                if decision_run.raw_output is None:
                    raise RuntimeError("Run1 raw intent output is missing")
                current_stage = "extraction"
                extraction_run = await self._run_extraction(
                    runtime=runtime,
                    record=record,
                    routing_result=decision_run.raw_output,
                    document=request.message,
                    request=request,
                    progress=progress,
                    emit=emit,
                )

                total_usage = progress.usage_snapshot()
                if record.intent_stage is None or record.extraction_stage is None:
                    raise RuntimeError("fetch stage snapshots are incomplete")
                stage_usage_total = _add_usage(
                    record.intent_stage.usage,
                    record.extraction_stage.usage,
                )
                if stage_usage_total != total_usage:
                    raise RuntimeError("fetch stage usage does not equal total usage")

                result_warnings: list[PublicWarning] | None = None
                if extraction_run.finish_reason == "length":
                    result_warnings = [
                        PublicWarning(
                            code="model_output_truncated",
                            message="模型输出达到长度上限，结果可能不完整",
                            stage="extraction",
                        )
                    ]
                    self._log_model_failure(
                        stage="extraction",
                        model_name=self._model_name,
                        error_category="model_output_truncated",
                        finish_reason="length",
                        warning=True,
                    )

                return await complete(
                    extraction_run.output,
                    result_format="text",
                    warnings=result_warnings,
                )
        except asyncio.CancelledError as cancellation:
            if record is not None and not completion_persisted:
                await self._persist_cancelled_best_effort(
                    record=record,
                    stage=current_stage,
                    progress=progress,
                    run_started_at=run_started_at,
                )
            raise cancellation
        except AppError as error:
            if record is not None and not completion_persisted:
                try:
                    await self._persist_terminal_failure(
                        record=record,
                        error=error,
                        progress=progress,
                        run_started_at=run_started_at,
                        status="failed",
                        emit=emit,
                    )
                except asyncio.CancelledError:
                    await self._persist_cancelled_best_effort(
                        record=record,
                        stage=current_stage,
                        progress=progress,
                        run_started_at=run_started_at,
                    )
                    raise
                except _RunStoreReconciliationFailure as reconciliation_failure:
                    if reconciliation_failure.cancellation is not None:
                        raise reconciliation_failure.cancellation from None
                    raise InternalError(stage="run") from None
                except _RunStoreFailure:
                    raise InternalError(stage="run") from None
            raise
        except Exception as error:
            self._log_error_type(current_stage, error)
            public_error = InternalError(stage=current_stage)
            if record is not None and not completion_persisted:
                try:
                    await self._persist_terminal_failure(
                        record=record,
                        error=public_error,
                        progress=progress,
                        run_started_at=run_started_at,
                        status="failed",
                        emit=emit,
                    )
                except asyncio.CancelledError:
                    await self._persist_cancelled_best_effort(
                        record=record,
                        stage=current_stage,
                        progress=progress,
                        run_started_at=run_started_at,
                    )
                    raise
                except _RunStoreReconciliationFailure as reconciliation_failure:
                    if reconciliation_failure.cancellation is not None:
                        raise reconciliation_failure.cancellation from None
                    raise InternalError(stage="run") from None
                except _RunStoreFailure:
                    raise InternalError(stage="run") from None
            raise public_error from None

    async def _run_intent(
        self,
        *,
        runtime: PydanticFetchRuntime,
        record: RunRecord,
        prompt: str,
        request: FetchRunRequest,
        progress: FetchRunProgress,
        emit: ExternalEmitter,
    ) -> RuntimeRunResult[FetchDecision]:
        stage_started_at = perf_counter()
        usage_before = progress.usage_snapshot()
        try:
            progress.start_run()
            result = await runtime.run_intent(
                prompt=prompt,
                thinking_level=request.thinking_level,
                usage=progress.usage,
                emit=lambda event: self._emit(event, emit),
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                allowed_capabilities=frozenset(),
                usage_before=usage_before,
                usage=progress.usage,
            )
        except asyncio.CancelledError:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="cancelled",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise
        except (_ExternalEmitFailure, _RunStoreFailure):
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise
        except ModelHTTPError as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            public_error = ModelServiceRequestError(
                status_code=error.status_code,
                stage="intent",
            )
            self._log_model_http_error("intent", error, public_error.code)
            raise public_error from error
        except IntentOutputValidationError as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            self._log_model_failure(
                stage="intent",
                model_name=self._model_name,
                error_category=error.code,
                finish_reason="length" if error.code == "intent_output_truncated" else None,
            )
            raise IntentOutputError(error.code) from error
        except (
            ContentFilterError,
            IncompleteToolCall,
            UnexpectedModelBehavior,
            ModelAPIError,
        ) as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise self._model_failure("intent", error) from error
        except Exception as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            self._log_error_type("intent", error)
            raise IntentRunFailedError() from error

        record.intent_stage = StageSnapshot(
            name="intent",
            status="completed",
            duration_ms=_duration_ms(stage_started_at),
            usage=result.usage_delta,
        )
        return result

    async def _run_extraction(
        self,
        *,
        runtime: PydanticFetchRuntime,
        record: RunRecord,
        routing_result: str,
        document: str,
        request: FetchRunRequest,
        progress: FetchRunProgress,
        emit: ExternalEmitter,
    ) -> BusinessRuntimeRunResult:
        stage_started_at = perf_counter()
        usage_before = progress.usage_snapshot()
        selected_skill_id: str | None = None

        async def emit_extraction_event(event: RunEvent) -> None:
            nonlocal selected_skill_id
            if event.event_type == "output.delta":
                await self._emit_external(emit, event)
                return
            await self._emit(event, emit)
            if (
                event.event_type == "capability.loaded"
                and event.data is not None
                and event.data.capability_id is not None
            ):
                if selected_skill_id is not None and selected_skill_id != event.data.capability_id:
                    raise SkillSelectionError("Run2 loaded multiple business Skills")
                selected_skill_id = event.data.capability_id
                record.selected_skill_id = selected_skill_id
                await self._update_record(record)
                await self._emit(
                    RunEvent(
                        run_id=record.run_id,
                        event_type="skill.selected",
                        stage="router",
                        status="completed",
                        message=f"正在加载 {selected_skill_id}",
                        data=PublicEventData(skill_id=selected_skill_id),
                    ),
                    emit,
                )

        try:
            progress.start_run()
            result = await runtime.run_extraction(
                routing_result=routing_result,
                document=document,
                thinking_level=request.thinking_level,
                usage=progress.usage,
                emit=emit_extraction_event,
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                allowed_capabilities=runtime.enabled_business_skill_ids,
                usage_before=usage_before,
                usage=progress.usage,
            )
        except asyncio.CancelledError:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="cancelled",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise
        except (_ExternalEmitFailure, _RunStoreFailure):
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise
        except SkillSelectionError as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            self._log_error_type("router", error)
            raise SkillSelectionFailedError() from error
        except ModelHTTPError as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            public_error = ModelServiceRequestError(
                status_code=error.status_code,
                stage="extraction",
            )
            self._log_model_http_error("extraction", error, public_error.code)
            raise public_error from error
        except (
            ContentFilterError,
            IncompleteToolCall,
            UnexpectedModelBehavior,
            ModelAPIError,
        ) as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            raise self._model_failure("extraction", error) from error
        except Exception as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=progress.usage_snapshot().delta_from(usage_before),
            )
            self._log_error_type("extraction", error)
            raise ExtractionRunFailedError() from error

        record.extraction_stage = StageSnapshot(
            name="extraction",
            status="completed",
            duration_ms=_duration_ms(stage_started_at),
            usage=result.usage_delta,
        )
        await self._update_record(record)
        return result

    async def _runtime_snapshot(
        self,
    ) -> tuple[PydanticFetchRuntime, SkillRuntimeRegistry]:
        if self._runtime_provider is not None:
            snapshot = await self._runtime_provider.get_snapshot()
            return snapshot.runtime, snapshot.runtime_registry
        if self._runtime is None or self._runtime_registry is None:
            raise RuntimeError("fetch runtime is not configured")
        return self._runtime, self._runtime_registry

    @staticmethod
    def _verify_runtime_result(
        result: _RuntimeMetadata,
        *,
        allowed_capabilities: frozenset[str],
        usage_before: UsageSnapshot,
        usage: RunUsage,
    ) -> None:
        actual_delta = UsageSnapshot.from_usage(usage).delta_from(usage_before)
        if result.usage_delta != actual_delta:
            raise RuntimeError("runtime usage delta does not match shared usage")
        if not result.loaded_capabilities.issubset(allowed_capabilities):
            raise RuntimeError("runtime loaded an unexpected capability")
        if len(result.loaded_capabilities) > 1:
            raise SkillSelectionError("runtime loaded multiple capabilities")
        if result.model_request_count != actual_delta.requests:
            raise RuntimeError("runtime model request count does not match usage")

    def _safe_logfire_url(self, value: str | None) -> HttpUrl | None:
        if value is None:
            return None
        try:
            return HttpUrl(value)
        except ValueError as error:
            self._log_error_type("trace URL validation", error)
            return None

    @staticmethod
    def _build_prompt(request: FetchRunRequest) -> str:
        return request.message

    async def _create_record(self, record: RunRecord) -> None:
        try:
            await self._run_store.create(record)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._log_error_type("run store create", error)
            raise _RunStoreFailure() from error

    async def _append_event(self, event: RunEvent) -> None:
        try:
            await self._run_store.append_event(event.run_id, event)
            return
        except asyncio.CancelledError as cancellation:
            state = await self._event_persistence_state(event)
            if state == "persisted":
                raise _PersistedAppendCancellation(cancellation) from None
            if state == "unknown":
                raise _RunStoreReconciliationFailure(cancellation) from None
            raise
        except Exception as error:
            self._log_error_type("run store append event", error)
            append_error = error

        state = await self._event_persistence_state(event)
        if state == "persisted":
            return
        if state == "unknown":
            raise _RunStoreReconciliationFailure() from append_error

        try:
            await self._run_store.append_event(event.run_id, event)
        except asyncio.CancelledError as cancellation:
            state = await self._event_persistence_state(event)
            if state == "persisted":
                raise _PersistedAppendCancellation(cancellation) from None
            if state == "unknown":
                raise _RunStoreReconciliationFailure(cancellation) from None
            raise
        except Exception as error:
            self._log_error_type("run store append event retry", error)
            state = await self._event_persistence_state(event)
            if state == "persisted":
                return
            if state == "unknown":
                raise _RunStoreReconciliationFailure() from error
            raise _RunStoreFailure() from error

    async def _event_persistence_state(
        self,
        expected: RunEvent,
    ) -> _PersistenceState:
        try:
            record = await self._run_store.get(expected.run_id)
        except asyncio.CancelledError as error:
            self._log_error_type("run store event reconciliation", error)
            return "unknown"
        except Exception as error:
            self._log_error_type("run store event reconciliation", error)
            return "unknown"
        if record is None:
            return "absent"
        if any(event.event_id == expected.event_id for event in record.events):
            return "persisted"
        return "absent"

    async def _update_record(self, record: RunRecord) -> None:
        try:
            await self._run_store.update(record)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._log_error_type("run store update", error)
            raise _RunStoreFailure() from error

    async def _update_completed_record(
        self,
        record: RunRecord,
    ) -> asyncio.CancelledError | None:
        return await self._update_terminal_record(record, retry_cancellation=False)

    async def _update_terminal_record(
        self,
        record: RunRecord,
        *,
        retry_cancellation: bool,
    ) -> asyncio.CancelledError | None:
        for attempt in range(2):
            try:
                await self._update_record(record)
                return None
            except asyncio.CancelledError as cancellation:
                state = await self._terminal_record_persistence_state(record)
                if state == "persisted":
                    return cancellation
                if state == "unknown":
                    raise _RunStoreReconciliationFailure(cancellation) from None
                if not retry_cancellation or attempt == 1:
                    raise
            except _RunStoreFailure as update_error:
                state = await self._terminal_record_persistence_state(record)
                if state == "persisted":
                    return None
                if state == "unknown":
                    raise _RunStoreReconciliationFailure() from update_error
                if attempt == 1:
                    raise
        raise RuntimeError("terminal update retry loop exhausted")

    async def _terminal_record_persistence_state(
        self,
        expected: RunRecord,
    ) -> _PersistenceState:
        try:
            record = await self._run_store.get(expected.run_id)
        except asyncio.CancelledError as error:
            self._log_error_type("run store terminal reconciliation", error)
            return "unknown"
        except Exception as error:
            self._log_error_type("run store terminal reconciliation", error)
            return "unknown"
        if record is None:
            return "absent"
        persisted = record.model_dump(
            mode="python",
            exclude={"events"},
            warnings="none",
        ) == expected.model_dump(
            mode="python",
            exclude={"events"},
            warnings="none",
        )
        return "persisted" if persisted else "absent"

    async def _update_cancelled_record(self, record: RunRecord) -> None:
        await self._update_terminal_record(record, retry_cancellation=True)

    async def _emit(self, event: RunEvent, emit: ExternalEmitter) -> None:
        try:
            await self._append_event(event)
        except _RunStoreReconciliationFailure as reconciliation_failure:
            if reconciliation_failure.cancellation is not None:
                raise reconciliation_failure.cancellation from None
            raise
        except _PersistedAppendCancellation as persisted_cancellation:
            raise persisted_cancellation.cancellation from None
        await self._emit_external(emit, event)

    async def _emit_external(self, emit: ExternalEmitter, event: RunEvent) -> None:
        try:
            outcome = emit(event)
            if inspect.isawaitable(outcome):
                await outcome
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._log_error_type("external emit", error)
            raise _ExternalEmitFailure() from None

    async def _persist_terminal_failure(
        self,
        *,
        record: RunRecord,
        error: AppError,
        progress: FetchRunProgress,
        run_started_at: float,
        status: Literal["failed", "cancelled"],
        emit: ExternalEmitter | None,
    ) -> None:
        public_error = error.to_public_error()
        record.status = "cancelled" if status == "cancelled" else "failed"
        record.duration_ms = _duration_ms(run_started_at)
        record.usage = progress.usage_snapshot()
        record.error = public_error
        failure_event = RunEvent(
            run_id=record.run_id,
            event_type="run.failed",
            stage=error.stage or "run",
            status="cancelled" if status == "cancelled" else "failed",
            message=public_error.message,
            error=public_error,
            usage_delta=record.usage,
            data=PublicEventData(
                trace_available=True,
                model=self._model_name,
                requested_thinking=record.requested_thinking,
                effective_thinking=record.effective_thinking,
                model_request_count=progress.usage.requests,
                run_count=progress.run_count,
                duration_ms=record.duration_ms,
            ),
        )

        if status == "cancelled":
            await self._update_cancelled_record(record)
        else:
            await self._update_terminal_record(record, retry_cancellation=False)
        try:
            await self._append_event(failure_event)
        except _RunStoreReconciliationFailure as reconciliation_failure:
            self._log_error_type(
                "terminal store reconciliation",
                reconciliation_failure,
            )
            return
        except _PersistedAppendCancellation as persisted_cancellation:
            self._log_error_type(
                "terminal store append",
                persisted_cancellation.cancellation,
            )
            return

        if emit is not None:
            try:
                await self._emit_external(emit, failure_event)
            except asyncio.CancelledError as cancellation:
                if status == "failed":
                    self._log_error_type("terminal external emit", cancellation)
                    return
                raise
            except _ExternalEmitFailure:
                return

    async def _persist_cancelled_best_effort(
        self,
        *,
        record: RunRecord,
        stage: RunStageName,
        progress: FetchRunProgress,
        run_started_at: float,
    ) -> None:
        try:
            await self._persist_terminal_failure(
                record=record,
                error=ClientDisconnectedError(stage=stage),
                progress=progress,
                run_started_at=run_started_at,
                status="cancelled",
                emit=None,
            )
        except (asyncio.CancelledError, _RunStoreFailure) as store_error:
            self._log_error_type("cancelled terminal persistence", store_error)

    @staticmethod
    def _log_error_type(stage: str, error: BaseException) -> None:
        _LOGGER.error("Fetch Agent %s failed (%s)", stage, type(error).__name__)

    def _model_failure(
        self,
        stage: RunStageName,
        error: ContentFilterError | IncompleteToolCall | UnexpectedModelBehavior | ModelAPIError,
    ) -> ModelFailureError:
        if isinstance(error, ContentFilterError):
            code: ModelFailureCode = "model_content_filtered"
        elif isinstance(error, IncompleteToolCall):
            code = "model_tool_call_incomplete"
        elif isinstance(error, UnexpectedModelBehavior):
            code = "model_response_invalid"
        else:
            code = "model_request_failed"
        model_name = error.model_name if isinstance(error, ModelAPIError) else self._model_name
        self._log_model_failure(
            stage=stage,
            model_name=model_name,
            error_category=code,
        )
        return ModelFailureError(code=code, stage=stage)

    @staticmethod
    def _log_model_http_error(
        stage: RunStageName,
        error: ModelHTTPError,
        error_category: str,
    ) -> None:
        _LOGGER.error(
            "Fetch Agent model request failed stage=%s model=%s error_category=%s "
            "status_code=%s retry_after=%s",
            stage,
            error.model_name,
            error_category,
            error.status_code,
            error.retry_after,
        )

    @staticmethod
    def _log_model_failure(
        *,
        stage: RunStageName,
        model_name: str,
        error_category: str,
        finish_reason: str | None = None,
        warning: bool = False,
    ) -> None:
        log = _LOGGER.warning if warning else _LOGGER.error
        log(
            "Fetch Agent model result stage=%s model=%s error_category=%s finish_reason=%s",
            stage,
            model_name,
            error_category,
            finish_reason,
        )
