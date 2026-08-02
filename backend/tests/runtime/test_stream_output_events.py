from uuid import uuid4

from app.runtime.events import PublicEventData, RunEvent


def test_json_output_snapshot_is_a_typed_nonterminal_event() -> None:
    event = RunEvent(
        run_id=uuid4(),
        event_type="output.snapshot",
        stage="extraction",
        status="running",
        message="正在生成 JSON",
        data=PublicEventData(
            result_format="json",
            partial=True,
            result={"status": "success"},
        ),
    )

    assert event.data is not None
    assert event.data.partial is True
    assert event.data.result == {"status": "success"}


def test_text_output_delta_is_a_typed_nonterminal_event() -> None:
    event = RunEvent(
        run_id=uuid4(),
        event_type="output.delta",
        stage="extraction",
        status="running",
        message="正在生成内容",
        data=PublicEventData(
            result_format="markdown",
            partial=True,
            delta="新增内容",
        ),
    )

    assert event.data is not None
    assert event.data.delta == "新增内容"


def test_output_events_reject_the_wrong_payload_shape() -> None:
    run_id = uuid4()

    try:
        RunEvent(
            run_id=run_id,
            event_type="output.snapshot",
            stage="extraction",
            status="running",
            message="错误事件",
            data=PublicEventData(
                result_format="json",
                partial=True,
                delta="不能使用文本增量",
            ),
        )
    except ValueError:
        pass
    else:  # pragma: no cover - assertion branch
        raise AssertionError("JSON snapshot must reject text delta payloads")
