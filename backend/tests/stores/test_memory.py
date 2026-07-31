import asyncio
from uuid import UUID, uuid4

import pytest

from app.agents.fetch.models import ThinkingLevel
from app.runtime.events import RunEvent, RunRecord
from app.stores.memory import (
    ConversationTurn,
    InMemoryConversationStore,
    InMemoryRunStore,
)

STORE_PRIVATE_KEYS = (
    "apiKey",
    "apikey",
    "APIKEY",
    "documentPayload",
    "documentpayload",
    "DOCUMENTPAYLOAD",
    "systemPrompt",
    "systemprompt",
    "SYSTEMPROMPT",
    "skillInstructions",
    "skillcontent",
    "SKILLCONTENT",
    "SKILLINSTRUCTIONS",
    "chainOfThought",
    "chainofthought",
    "CHAINOFTHOUGHT",
    "reasoningcontent",
    "REASONINGTEXT",
    "thinkingContent",
    "thinkingcontent",
    "THINKINGCONTENT",
)


def _event(run_id: UUID, index: int = 0) -> RunEvent:
    return RunEvent(
        event_id=uuid4(),
        run_id=run_id,
        event_type="stage.started",
        stage="intent",
        status="running",
        message=f"事件 {index}",
        data={"index": index},
    )


@pytest.fixture
def run_store() -> InMemoryRunStore:
    return InMemoryRunStore()


@pytest.fixture
def conversation_store() -> InMemoryConversationStore:
    return InMemoryConversationStore()


@pytest.fixture
def sample_run_record() -> RunRecord:
    run_id = uuid4()
    return RunRecord(
        run_id=run_id,
        conversation_id=uuid4(),
        status="running",
        requested_thinking=ThinkingLevel.MEDIUM,
        effective_thinking="medium",
        model_name="deepseek-v4-flash",
        events=[_event(run_id)],
    )


async def test_run_store_copies_records_on_create(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    await run_store.create(sample_run_record)
    sample_run_record.events.clear()

    loaded = await run_store.get(sample_run_record.run_id)

    assert loaded is not None
    assert len(loaded.events) == 1


async def test_run_store_returns_an_immutable_copy(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    await run_store.create(sample_run_record)
    first = await run_store.get(sample_run_record.run_id)
    assert first is not None
    first.events.clear()

    second = await run_store.get(sample_run_record.run_id)

    assert second is not None
    assert len(second.events) == 1


async def test_run_store_copies_appended_events(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    empty_record = sample_run_record.model_copy(update={"events": []})
    event = _event(empty_record.run_id)
    original_message = event.message
    await run_store.create(empty_record)

    await run_store.append_event(empty_record.run_id, event)
    event.message = "调用方后续修改"
    loaded = await run_store.get(empty_record.run_id)

    assert loaded is not None
    assert [item.message for item in loaded.events] == [original_message]


@pytest.mark.parametrize("private_key", STORE_PRIVATE_KEYS)
@pytest.mark.parametrize("boundary", ("create", "append", "update"))
async def test_run_store_revalidates_nested_private_data_at_every_write_boundary(
    boundary: str,
    private_key: str,
    sample_run_record: RunRecord,
) -> None:
    run_store = InMemoryRunStore()

    if boundary == "create":
        record = sample_run_record.model_copy(deep=True)
        event = record.events[0]
        assert event.data is not None
        event.data["nested"] = [{"details": {private_key: "placeholder"}}]

        with pytest.raises(ValueError, match="private field"):
            await run_store.create(record)

        assert await run_store.get(record.run_id) is None
        return

    if boundary == "append":
        empty_record = sample_run_record.model_copy(update={"events": []})
        event = _event(empty_record.run_id)
        assert event.data is not None
        event.data["nested"] = [{"details": {private_key: "placeholder"}}]
        await run_store.create(empty_record)

        with pytest.raises(ValueError, match="private field"):
            await run_store.append_event(empty_record.run_id, event)

        loaded = await run_store.get(empty_record.run_id)
        assert loaded is not None
        assert loaded.events == []
        return

    await run_store.create(sample_run_record)
    updated = sample_run_record.model_copy(deep=True)
    event = updated.events[0]
    assert event.data is not None
    event.data["nested"] = [{"details": {private_key: "placeholder"}}]

    with pytest.raises(ValueError, match="private field"):
        await run_store.update(updated)

    loaded = await run_store.get(updated.run_id)
    assert loaded is not None
    assert loaded.events[0].data == {"index": 0}


async def test_run_store_copies_updated_records(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    await run_store.create(sample_run_record)
    updated = sample_run_record.model_copy(deep=True, update={"status": "completed"})

    await run_store.update(updated)
    updated.events.clear()
    loaded = await run_store.get(sample_run_record.run_id)

    assert loaded is not None
    assert loaded.status == "completed"
    assert len(loaded.events) == 1


async def test_run_store_concurrent_appends_do_not_lose_events(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    empty_record = sample_run_record.model_copy(update={"events": []})
    events = [_event(empty_record.run_id, index) for index in range(40)]
    await run_store.create(empty_record)

    await asyncio.gather(
        *(run_store.append_event(empty_record.run_id, event) for event in events)
    )
    loaded = await run_store.get(empty_record.run_id)

    assert loaded is not None
    assert len(loaded.events) == len(events)
    assert {event.event_id for event in loaded.events} == {
        event.event_id for event in events
    }


async def test_run_store_rejects_duplicate_create(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    await run_store.create(sample_run_record)

    with pytest.raises(ValueError, match="already exists"):
        await run_store.create(sample_run_record)


async def test_run_store_unknown_run_behavior_is_explicit(
    run_store: InMemoryRunStore,
    sample_run_record: RunRecord,
) -> None:
    missing = uuid4()

    assert await run_store.get(missing) is None
    with pytest.raises(KeyError, match=str(missing)):
        await run_store.append_event(missing, _event(missing))
    with pytest.raises(KeyError, match=str(missing)):
        await run_store.update(sample_run_record.model_copy(update={"run_id": missing}))


async def test_conversation_store_groups_turns_without_persisting(
    conversation_store: InMemoryConversationStore,
) -> None:
    conversation = await conversation_store.get_or_create(None)
    run_id = uuid4()

    await conversation_store.append_turn(
        conversation.id,
        user_message="提取",
        run_id=run_id,
    )
    loaded = await conversation_store.get(conversation.id)

    assert loaded is not None
    assert [turn.run_id for turn in loaded.turns] == [run_id]
    assert [turn.user_message for turn in loaded.turns] == ["提取"]


async def test_conversation_store_copies_created_and_loaded_records(
    conversation_store: InMemoryConversationStore,
) -> None:
    conversation = await conversation_store.get_or_create(None)
    conversation.turns.append(
        ConversationTurn(user_message="调用方修改", run_id=uuid4())
    )

    first = await conversation_store.get(conversation.id)
    assert first is not None
    assert first.turns == []
    await conversation_store.append_turn(
        conversation.id,
        user_message="提取",
        run_id=uuid4(),
    )
    first = await conversation_store.get(conversation.id)
    assert first is not None
    first.turns.clear()

    second = await conversation_store.get(conversation.id)

    assert second is not None
    assert len(second.turns) == 1


async def test_conversation_store_uses_requested_id_and_preserves_existing_turns(
    conversation_store: InMemoryConversationStore,
) -> None:
    conversation_id = uuid4()
    created = await conversation_store.get_or_create(conversation_id)
    run_id = uuid4()
    await conversation_store.append_turn(
        conversation_id,
        user_message="提取",
        run_id=run_id,
    )

    existing = await conversation_store.get_or_create(conversation_id)

    assert created.id == conversation_id
    assert [turn.run_id for turn in existing.turns] == [run_id]


async def test_conversation_store_unknown_behavior_is_explicit(
    conversation_store: InMemoryConversationStore,
) -> None:
    missing = uuid4()

    assert await conversation_store.get(missing) is None
    with pytest.raises(KeyError, match=str(missing)):
        await conversation_store.append_turn(
            missing,
            user_message="提取",
            run_id=uuid4(),
        )


async def test_new_store_instances_start_empty(sample_run_record: RunRecord) -> None:
    first_run_store = InMemoryRunStore()
    first_conversation_store = InMemoryConversationStore()
    conversation = await first_conversation_store.get_or_create(None)
    await first_run_store.create(sample_run_record)

    second_run_store = InMemoryRunStore()
    second_conversation_store = InMemoryConversationStore()

    assert await second_run_store.get(sample_run_record.run_id) is None
    assert await second_conversation_store.get(conversation.id) is None
