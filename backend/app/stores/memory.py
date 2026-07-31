import asyncio
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.runtime.events import RunEvent, RunRecord


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_message: str = Field(min_length=1, max_length=4_000)
    run_id: UUID
    created_at: datetime = Field(default_factory=_utc_now)

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        return _as_utc(value)


class ConversationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    created_at: datetime = Field(default_factory=_utc_now)
    turns: list[ConversationTurn] = Field(default_factory=list[ConversationTurn])

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        return _as_utc(value)


class ConversationStore(Protocol):
    async def get_or_create(self, conversation_id: UUID | None) -> ConversationRecord: ...

    async def get(self, conversation_id: UUID) -> ConversationRecord | None: ...

    async def append_turn(
        self,
        conversation_id: UUID,
        *,
        user_message: str,
        run_id: UUID,
    ) -> None: ...


class RunStore(Protocol):
    async def create(self, record: RunRecord) -> None: ...

    async def append_event(self, run_id: UUID, event: RunEvent) -> None: ...

    async def update(self, record: RunRecord) -> None: ...

    async def get(self, run_id: UUID) -> RunRecord | None: ...


class InMemoryConversationStore:
    def __init__(self) -> None:
        self._conversations: dict[UUID, ConversationRecord] = {}
        self._lock = asyncio.Lock()

    async def get_or_create(self, conversation_id: UUID | None) -> ConversationRecord:
        async with self._lock:
            resolved_id = conversation_id or uuid4()
            conversation = self._conversations.get(resolved_id)
            if conversation is None:
                conversation = ConversationRecord(id=resolved_id)
                self._conversations[resolved_id] = conversation.model_copy(deep=True)
            return conversation.model_copy(deep=True)

    async def get(self, conversation_id: UUID) -> ConversationRecord | None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            return None if conversation is None else conversation.model_copy(deep=True)

    async def append_turn(
        self,
        conversation_id: UUID,
        *,
        user_message: str,
        run_id: UUID,
    ) -> None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation is None:
                raise KeyError(f"conversation not found: {conversation_id}")
            turn = ConversationTurn(user_message=user_message, run_id=run_id)
            conversation.turns.append(turn.model_copy(deep=True))


class InMemoryRunStore:
    def __init__(self) -> None:
        self._runs: dict[UUID, RunRecord] = {}
        self._lock = asyncio.Lock()

    async def create(self, record: RunRecord) -> None:
        record_copy = record.model_copy(deep=True)
        validated_record = RunRecord.model_validate(
            record_copy.model_dump(mode="python", warnings="none")
        )
        async with self._lock:
            if validated_record.run_id in self._runs:
                raise ValueError(
                    f"run already exists: {validated_record.run_id}"
                )
            self._runs[validated_record.run_id] = validated_record

    async def append_event(self, run_id: UUID, event: RunEvent) -> None:
        async with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                raise KeyError(f"run not found: {run_id}")
            if event.run_id != run_id:
                raise ValueError("event run_id must match target run_id")
            event_copy = event.model_copy(deep=True)
            record.events.append(
                RunEvent.model_validate(
                    event_copy.model_dump(mode="python", warnings="none")
                )
            )

    async def update(self, record: RunRecord) -> None:
        record_copy = record.model_copy(deep=True)
        validated_record = RunRecord.model_validate(
            record_copy.model_dump(mode="python", warnings="none")
        )
        async with self._lock:
            current = self._runs.get(validated_record.run_id)
            if current is None:
                raise KeyError(f"run not found: {validated_record.run_id}")
            current_events = [
                event.model_copy(deep=True) for event in current.events
            ]
            replacement = validated_record.model_copy(
                deep=True,
                update={"events": current_events},
            )
            self._runs[validated_record.run_id] = RunRecord.model_validate(
                replacement.model_dump(mode="python", warnings="none")
            )

    async def get(self, run_id: UUID) -> RunRecord | None:
        async with self._lock:
            record = self._runs.get(run_id)
            return None if record is None else record.model_copy(deep=True)
