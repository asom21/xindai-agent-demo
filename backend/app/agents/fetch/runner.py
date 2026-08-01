from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from copy import copy
from time import perf_counter
from types import MappingProxyType
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import HttpUrl, PrivateAttr
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.usage import RunUsage, UsageLimits

from app.agents.fetch.models import (
    AccountStatementResult,
    FetchBusinessResult,
    FetchRunRequest,
    FinancialStatementResult,
    IntentResult,
    MaterialType,
    OtherMaterialResult,
    OtherTag,
    ThinkingLevel,
)
from app.agents.fetch.router import (
    FetchRoute,
    FetchRouteTable,
    ValidatorId,
)
from app.agents.fetch.router import (
    UnsupportedMaterialTypeError as RouteUnsupportedMaterialTypeError,
)
from app.agents.fetch.validators import (
    validate_account_statement,
    validate_balance_sheet,
    validate_cash_flow_statement,
    validate_income_statement,
    validate_other_material,
)
from app.core.errors import (
    AppError,
    ClientDisconnectedError,
    ExtractionRunFailedError,
    IntentRunFailedError,
    InternalError,
    UnsupportedMaterialTypeError,
    UsageLimitExceededError,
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
type FetchValidator = Callable[[FetchBusinessResult, IntentResult], FetchBusinessResult]
type UsageLimitsSource = UsageLimits | Callable[[], UsageLimits]
type _PersistenceState = Literal["persisted", "absent", "unknown"]

_OTHER_TAGS_CHECK = "other.tags_match_run_one"
_OTHER_ORIGINAL_TAGS_CHECK = "other.original_tags_match_run_one"


class EffectiveThinkingResolver(Protocol):
    def effective_thinking(
        self,
        level: ThinkingLevel,
    ) -> EffectiveThinking | None: ...


class _RuntimeMetadata(Protocol):
    usage_delta: UsageSnapshot
    loaded_capabilities: set[str]
    model_request_count: int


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


class _ValidatedOtherMaterialResult(OtherMaterialResult):
    _original_tags: tuple[OtherTag, ...] = PrivateAttr(default_factory=tuple)
    _source_error_message: str | None = PrivateAttr(default=None)

    @property
    def original_tags(self) -> tuple[OtherTag, ...]:
        return self._original_tags

    @property
    def source_error_message(self) -> str | None:
        return self._source_error_message

    @classmethod
    def from_validated(
        cls,
        result: OtherMaterialResult,
        *,
        original_tags: list[OtherTag],
        source_error_message: str | None,
    ) -> _ValidatedOtherMaterialResult:
        trusted = cls.model_validate(result.model_dump(mode="python", warnings="none"))
        trusted._original_tags = tuple(original_tags)
        trusted._source_error_message = source_error_message
        return trusted


def _require_financial_result(
    result: FetchBusinessResult,
    intent: IntentResult,
    expected_type: MaterialType,
) -> FinancialStatementResult:
    if not isinstance(result, FinancialStatementResult):
        raise TypeError("financial route returned a non-financial result")
    if result.document_type != intent.document_type or result.document_type != expected_type:
        raise ValueError("financial result material type does not match intent and route")
    return result


def _validate_balance_sheet(
    result: FetchBusinessResult,
    intent: IntentResult,
) -> FetchBusinessResult:
    return validate_balance_sheet(
        _require_financial_result(result, intent, MaterialType.BALANCE_SHEET)
    )


def _validate_cash_flow_statement(
    result: FetchBusinessResult,
    intent: IntentResult,
) -> FetchBusinessResult:
    return validate_cash_flow_statement(
        _require_financial_result(result, intent, MaterialType.CASH_FLOW_STATEMENT)
    )


def _validate_income_statement(
    result: FetchBusinessResult,
    intent: IntentResult,
) -> FetchBusinessResult:
    return validate_income_statement(
        _require_financial_result(result, intent, MaterialType.INCOME_STATEMENT)
    )


def _validate_account(
    result: FetchBusinessResult,
    intent: IntentResult,
) -> FetchBusinessResult:
    if not isinstance(result, AccountStatementResult):
        raise TypeError("account route returned a non-account result")
    if result.document_type != intent.document_type:
        raise ValueError("account result material type does not match intent")
    return validate_account_statement(result)


def _validate_other(
    result: FetchBusinessResult,
    intent: IntentResult,
) -> FetchBusinessResult:
    if not isinstance(result, OtherMaterialResult):
        raise TypeError("other route returned a non-other result")
    if result.document_type != intent.document_type:
        raise ValueError("other result material type does not match intent")
    if isinstance(result, _ValidatedOtherMaterialResult):
        original_tags = list(result.original_tags)
        source_error_message = result.source_error_message
    else:
        original_tags = list(result.tags)
        source_error_message = result.error_message
    validated = validate_other_material(result, intent.tags)
    if validated.validation is None:
        raise RuntimeError("other validation summary is missing")

    tags_mismatched = original_tags != intent.tags
    checks = [
        check.model_copy(
            update={
                "name": _OTHER_ORIGINAL_TAGS_CHECK,
                "status": "failed" if tags_mismatched else "passed",
            }
        )
        if check.name == _OTHER_TAGS_CHECK
        else check
        for check in validated.validation.checks
    ]
    if any(check.status == "failed" for check in checks):
        validation_status = "failed"
    elif any(check.status == "skipped" for check in checks):
        validation_status = "partial"
    else:
        validation_status = "passed"

    updates: dict[str, object] = {
        "tags": list(intent.tags),
        "status": "success" if validation_status == "passed" else "validation_warning",
        "validation": validated.validation.model_copy(
            update={"status": validation_status, "checks": checks}
        ),
    }
    if tags_mismatched:
        original_json = json.dumps(
            [tag.value for tag in original_tags],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        normalized_json = json.dumps(
            [tag.value for tag in intent.tags],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        provenance = "；".join(
            (
                f"原始 tags（模型提取）：{original_json}",
                f"已规范化为 Run 1 tags：{normalized_json}",
            )
        )
        updates["error_message"] = (
            provenance
            if source_error_message is None
            else f"{source_error_message}；{provenance}"
        )
    else:
        updates["error_message"] = source_error_message

    normalized = validated.model_copy(update=updates)
    return _ValidatedOtherMaterialResult.from_validated(
        normalized,
        original_tags=original_tags,
        source_error_message=source_error_message,
    )


DEFAULT_FETCH_VALIDATORS: Mapping[str, FetchValidator] = MappingProxyType(
    {
        ValidatorId.BALANCE_SHEET: _validate_balance_sheet,
        ValidatorId.CASH_FLOW_STATEMENT: _validate_cash_flow_statement,
        ValidatorId.INCOME_STATEMENT: _validate_income_statement,
        ValidatorId.ACCOUNT_STATEMENT: _validate_account,
        ValidatorId.OTHER_MATERIAL: _validate_other,
    }
)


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
        validators: Mapping[str, FetchValidator],
        conversation_store: ConversationStore,
        run_store: RunStore,
        trace_manager: TraceManager,
        model_name: str,
        usage_limits: UsageLimitsSource,
        thinking_resolver: EffectiveThinkingResolver,
    ) -> None:
        self._runtime = runtime
        self._route_table = route_table
        self._validators = MappingProxyType(dict(validators))
        self._conversation_store = conversation_store
        self._run_store = run_store
        self._trace_manager = trace_manager
        self._model_name = model_name
        self._usage_limits_source = usage_limits
        self._thinking_resolver = thinking_resolver

    async def run(
        self,
        request: FetchRunRequest,
        *,
        emit: ExternalEmitter,
    ) -> FetchBusinessResult:
        run_id = uuid4()
        run_started_at = perf_counter()
        usage = RunUsage()
        limits = self._new_usage_limits()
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
                intent_run = await self._run_intent(
                    record=record,
                    prompt=prompt,
                    request=request,
                    usage=usage,
                    limits=limits,
                    emit=emit,
                )
                intent = intent_run.output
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
                except RouteUnsupportedMaterialTypeError as error:
                    self._log_error_type("router", error)
                    raise UnsupportedMaterialTypeError() from error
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
                    usage=usage,
                    limits=limits,
                    emit=emit,
                )

                current_stage = "validation"
                await self._emit(
                    RunEvent(
                        run_id=run_id,
                        event_type="stage.started",
                        stage="validation",
                        status="running",
                        message="正在校验输出",
                    ),
                    emit,
                )
                validator = self._validators.get(route.validator)
                if validator is None:
                    raise RuntimeError("fetch route validator is not registered")
                try:
                    business_result = validator(extraction_run.output, intent)
                except Exception as error:
                    self._log_error_type("validation", error)
                    raise InternalError(stage="validation") from error

                record.validation = business_result.validation
                total_usage = UsageSnapshot.from_usage(usage)
                if record.intent_stage is None or record.extraction_stage is None:
                    raise RuntimeError("fetch stage snapshots are incomplete")
                stage_usage_total = _add_usage(
                    record.intent_stage.usage,
                    record.extraction_stage.usage,
                )
                if stage_usage_total != total_usage:
                    raise RuntimeError("fetch stage usage does not equal total usage")

                record.status = "completed"
                record.duration_ms = _duration_ms(run_started_at)
                record.usage = total_usage
                model_request_count = (
                    intent_run.model_request_count
                    + extraction_run.model_request_count
                )
                current_stage = "run"
                completed = RunEvent(
                    run_id=run_id,
                    event_type="run.completed",
                    stage="run",
                    status="completed",
                    message="处理完成",
                    usage_delta=total_usage,
                    data=PublicEventData(
                        trace_available=True,
                        conversation_id=conversation.id,
                        model=self._model_name,
                        requested_thinking=request.thinking_level,
                        effective_thinking=effective_thinking,
                        model_request_count=model_request_count,
                        run_count=2,
                        duration_ms=record.duration_ms,
                        validation=record.validation,
                        result=business_result,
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
                return business_result
        except asyncio.CancelledError as cancellation:
            if record is not None and not completion_persisted:
                await self._persist_cancelled_best_effort(
                    record=record,
                    stage=current_stage,
                    usage=usage,
                    run_started_at=run_started_at,
                )
            raise cancellation
        except AppError as error:
            if record is not None and not completion_persisted:
                try:
                    await self._persist_terminal_failure(
                        record=record,
                        error=error,
                        usage=usage,
                        run_started_at=run_started_at,
                        status="failed",
                        emit=emit,
                    )
                except asyncio.CancelledError:
                    await self._persist_cancelled_best_effort(
                        record=record,
                        stage=current_stage,
                        usage=usage,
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
                        usage=usage,
                        run_started_at=run_started_at,
                        status="failed",
                        emit=emit,
                    )
                except asyncio.CancelledError:
                    await self._persist_cancelled_best_effort(
                        record=record,
                        stage=current_stage,
                        usage=usage,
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
        usage: RunUsage,
        limits: UsageLimits,
        emit: ExternalEmitter,
    ) -> RuntimeRunResult[IntentResult]:
        stage_started_at = perf_counter()
        usage_before = UsageSnapshot.from_usage(usage)
        try:
            result = await self._runtime.run_intent(
                prompt=prompt,
                thinking_level=request.thinking_level,
                usage=usage,
                usage_limits=limits,
                emit=lambda event: self._emit(event, emit),
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                expected_capability=self._route_table.intent_skill,
                usage_before=usage_before,
                usage=usage,
            )
        except asyncio.CancelledError:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="cancelled",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            raise
        except UsageLimitExceeded as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            self._log_error_type("intent", error)
            raise UsageLimitExceededError(stage="intent") from error
        except (_ExternalEmitFailure, _RunStoreFailure):
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            raise
        except Exception as error:
            record.intent_stage = StageSnapshot(
                name="intent",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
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
        usage: RunUsage,
        limits: UsageLimits,
        emit: ExternalEmitter,
    ) -> BusinessRuntimeRunResult:
        stage_started_at = perf_counter()
        usage_before = UsageSnapshot.from_usage(usage)
        extraction_started = False

        async def emit_extraction_event(event: RunEvent) -> None:
            nonlocal extraction_started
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
            result = await self._runtime.run_extraction(
                route=route,
                prompt=prompt,
                thinking_level=request.thinking_level,
                usage=usage,
                usage_limits=limits,
                emit=emit_extraction_event,
                run_id=record.run_id,
            )
            self._verify_runtime_result(
                result,
                expected_capability=route.skill_id,
                usage_before=usage_before,
                usage=usage,
            )
            if not extraction_started:
                raise RuntimeError("extraction capability event was not observed")
        except asyncio.CancelledError:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="cancelled",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            raise
        except UsageLimitExceeded as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            self._log_error_type("extraction", error)
            raise UsageLimitExceededError(stage="extraction") from error
        except (_ExternalEmitFailure, _RunStoreFailure):
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
            )
            raise
        except Exception as error:
            record.extraction_stage = StageSnapshot(
                name="extraction",
                status="failed",
                duration_ms=_duration_ms(stage_started_at),
                usage=UsageSnapshot.from_usage(usage).delta_from(usage_before),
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

    def _new_usage_limits(self) -> UsageLimits:
        source = self._usage_limits_source
        configured = source() if callable(source) else source
        return copy(configured)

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
                "document_payload": request.document_payload,
                "message": request.message,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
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
        usage: RunUsage,
        run_started_at: float,
        status: Literal["failed", "cancelled"],
        emit: ExternalEmitter | None,
    ) -> None:
        public_error = error.to_public_error()
        record.status = "cancelled" if status == "cancelled" else "failed"
        record.duration_ms = _duration_ms(run_started_at)
        record.usage = UsageSnapshot.from_usage(usage)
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
        usage: RunUsage,
        run_started_at: float,
    ) -> None:
        try:
            await self._persist_terminal_failure(
                record=record,
                error=ClientDisconnectedError(stage=stage),
                usage=usage,
                run_started_at=run_started_at,
                status="cancelled",
                emit=None,
            )
        except (asyncio.CancelledError, _RunStoreFailure) as store_error:
            self._log_error_type("cancelled terminal persistence", store_error)

    @staticmethod
    def _log_error_type(stage: str, error: BaseException) -> None:
        _LOGGER.error("Fetch Agent %s failed (%s)", stage, type(error).__name__)
