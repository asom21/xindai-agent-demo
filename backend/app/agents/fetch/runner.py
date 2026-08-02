from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import HttpUrl
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import (
    DirectAnswerReason,
    DirectAnswerResult,
    FetchDecision,
    FetchResult,
    FetchRunRequest,
    IntentResult,
    RespondDecision,
    ResultFormat,
    ThinkingLevel,
)
from app.agents.fetch.router import FetchRoute, FetchRouteTable
from app.agents.fetch.router import (
    UnsupportedMaterialTypeError as RouteUnsupportedMaterialTypeError,
)
from app.core.errors import (
    AppError,
    ClientDisconnectedError,
    ExtractionRunFailedError,
    IntentRunFailedError,
    InternalError,
)
from app.observability.tracing import TraceManager
from app.runtime.events import (
    PublicEventData,
    RunEvent,
    RunRecord,
    RunStageName,
    StageSnapshot,
    UsageSnapshot,
)
from app.runtime.model import EffectiveThinking
from app.runtime.pydantic_runtime import (
    BusinessRuntimeRunResult,
    PydanticFetchRuntime,
    RuntimeRunResult,
)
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


def _result_format_for_route(route: FetchRoute) -> ResultFormat:
    return route.output_mode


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
        runtime: PydanticFetchRuntime,
        route_table: FetchRouteTable,
        conversation_store: ConversationStore,
        run_store: RunStore,
        trace_manager: TraceManager,
        model_name: str,
        thinking_resolver: EffectiveThinkingResolver,
    ) -> None:
        self._runtime = runtime
        self._route_table = route_table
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
                    record=record,
                    prompt=prompt,
                    request=request,
                    progress=progress,
                    emit=emit,
                )
                decision = decision_run.output
                if isinstance(decision, RespondDecision):
                    direct_result = DirectAnswerResult.model_validate(
                        decision.response.model_dump()
                    )
                    if direct_result.reason is DirectAnswerReason.UNSUPPORTED_MATERIAL:
                        raise IntentRunFailedError()
                    await self._emit(
                        RunEvent(
                            run_id=run_id,
                            event_type="direct_answer.completed",
                            stage="router",
                            status="completed",
                            message="已生成直接回复",
                        ),
                        emit,
                    )
                    return await complete(direct_result, result_format="text")
                if self._document_is_blank(request.document_text):
                    direct_result = self._missing_document_answer()
                    await self._emit(
                        RunEvent(
                            run_id=run_id,
                            event_type="direct_answer.completed",
                            stage="router",
                            status="completed",
                            message="已生成材料补充说明",
                        ),
                        emit,
                    )
                    return await complete(direct_result, result_format="text")
                intent = decision.intent
                record.intent = intent
                await self._update_record(record)
                await self._emit(
                    RunEvent(
                        run_id=run_id,
                        event_type="intent.completed",
                        stage="intent",
                        status="completed",
                        message=f"已识别 {intent.document_type.value}",
                        data=PublicEventData(intent=intent),
                    ),
                    emit,
                )

                current_stage = "router"
                try:
                    route = self._route_table.select(intent.document_type)
                except RouteUnsupportedMaterialTypeError:
                    direct_result = self._unsupported_material_answer(intent)
                    await self._emit(
                        RunEvent(
                            run_id=run_id,
                            event_type="direct_answer.completed",
                            stage="router",
                            status="completed",
                            message="已生成材料支持说明",
                        ),
                        emit,
                    )
                    return await complete(direct_result, result_format="text")
                record.selected_skill_id = route.skill_id
                await self._update_record(record)
                await self._emit(
                    RunEvent(
                        run_id=run_id,
                        event_type="skill.selected",
                        stage="router",
                        status="completed",
                        message=f"正在加载 {route.skill_id}",
                        data=PublicEventData(skill_id=route.skill_id),
                    ),
                    emit,
                )

                current_stage = "extraction"
                extraction_run = await self._run_extraction(
                    record=record,
                    route=route,
                    prompt=prompt,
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

                return await complete(
                    extraction_run.output,
                    result_format=_result_format_for_route(route),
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
            result = await self._runtime.run_intent(
                prompt=prompt,
                thinking_level=request.thinking_level,
                usage=progress.usage,
                emit=lambda event: self._emit(event, emit),
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                expected_capability=self._route_table.intent_skill,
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
        record: RunRecord,
        route: FetchRoute,
        prompt: str,
        request: FetchRunRequest,
        progress: FetchRunProgress,
        emit: ExternalEmitter,
    ) -> BusinessRuntimeRunResult:
        stage_started_at = perf_counter()
        usage_before = progress.usage_snapshot()
        extraction_started = False

        async def emit_extraction_event(event: RunEvent) -> None:
            nonlocal extraction_started
            if event.event_type in {"output.snapshot", "output.delta"}:
                await self._emit_external(emit, event)
                return
            await self._emit(event, emit)
            if (
                not extraction_started
                and event.event_type == "capability.loaded"
                and event.data is not None
                and event.data.capability_id == route.skill_id
            ):
                extraction_started = True
                await self._emit(
                    RunEvent(
                        run_id=record.run_id,
                        event_type="stage.started",
                        stage="extraction",
                        status="running",
                        message="正在执行结构化提取",
                        data=PublicEventData(skill_id=route.skill_id),
                    ),
                    emit,
                )

        try:
            progress.start_run()
            result = await self._runtime.run_extraction(
                route=route,
                prompt=prompt,
                thinking_level=request.thinking_level,
                usage=progress.usage,
                emit=emit_extraction_event,
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                expected_capability=route.skill_id,
                usage_before=usage_before,
                usage=progress.usage,
            )
            if not extraction_started:
                raise RuntimeError("extraction capability event was not observed")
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

    @staticmethod
    def _verify_runtime_result(
        result: _RuntimeMetadata,
        *,
        expected_capability: str,
        usage_before: UsageSnapshot,
        usage: RunUsage,
    ) -> None:
        actual_delta = UsageSnapshot.from_usage(usage).delta_from(usage_before)
        if result.usage_delta != actual_delta:
            raise RuntimeError("runtime usage delta does not match shared usage")
        if result.loaded_capabilities != {expected_capability}:
            raise RuntimeError("runtime loaded an unexpected capability set")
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
        return json.dumps(
            {
                "document_text": request.document_text,
                "message": request.message,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @staticmethod
    def _unsupported_material_answer(intent: IntentResult) -> DirectAnswerResult:
        return DirectAnswerResult(
            reason=DirectAnswerReason.UNSUPPORTED_MATERIAL,
            answer=(
                f"已识别材料类型为 {intent.document_type.value}，"
                "但当前取数 Agent 尚未配置该类型的提取能力。"
            ),
            detected_document_type=intent.document_type,
        )

    @staticmethod
    def _document_is_blank(document_text: str | None) -> bool:
        return document_text is None or not document_text.strip()

    @staticmethod
    def _missing_document_answer() -> DirectAnswerResult:
        return DirectAnswerResult(
            reason=DirectAnswerReason.MISSING_DOCUMENT,
            answer="请补充需要取数的材料正文后再试。",
        )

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
