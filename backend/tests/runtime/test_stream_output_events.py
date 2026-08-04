from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.runtime.events import PublicEventData, RunEvent


def test_text_output_delta_is_the_only_typed_preview_event() -> None:
    event = RunEvent(
        run_id=uuid4(),
        event_type="output.delta",
        stage="extraction",
        status="running",
        message="正在生成内容",
        data=PublicEventData(
            result_format="text",
            partial=True,
            delta='{"company_name":"示例',
        ),
    )

    assert event.data is not None
    assert event.data.delta == '{"company_name":"示例'


def test_output_snapshot_is_not_a_public_event() -> None:
    with pytest.raises(ValidationError, match="event_type"):
        RunEvent.model_validate(
            {
                "run_id": uuid4(),
                "event_type": "output.snapshot",
                "stage": "extraction",
                "status": "running",
                "message": "旧事件",
            }
        )


def test_output_delta_requires_text_format() -> None:
    with pytest.raises(ValidationError, match="result_format"):
        PublicEventData(
            result_format="json",  # type: ignore[arg-type]
            partial=True,
            delta="{}",
        )
