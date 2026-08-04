import pytest
from pydantic import TypeAdapter, ValidationError

from app.agents.fetch import models as fetch_models
from app.agents.fetch.models import (
    FetchBusinessResult,
    FetchDecision,
    FetchRunRequest,
    IntentResult,
    RouteDecision,
    ThinkingLevel,
)


def test_intent_model_accepts_config_driven_type_and_tag_without_business_enum() -> None:
    result = IntentResult(
        document_type="Future_Document",
        tag="未来标签",
    )

    assert result.document_type == "Future_Document"
    assert result.tag == "未来标签"


@pytest.mark.parametrize("document_type", ["", "other type", "1Document", "材料"])
def test_intent_model_rejects_invalid_stable_type_id(document_type: str) -> None:
    with pytest.raises(ValidationError, match="document_type"):
        IntentResult(
            document_type=document_type,
            tag="",
        )


@pytest.mark.parametrize(
    "message",
    ["普通材料文本", "# Markdown 标题\n\n材料正文", '{"rows":[1,2,3]}'],
)
def test_fetch_request_accepts_any_non_blank_message(message: str) -> None:
    request = FetchRunRequest(message=message)

    assert request.message == message
    assert request.thinking_level is ThinkingLevel.LOW


@pytest.mark.parametrize("message", ["", "   ", "\u2003\t\r\n"])
def test_fetch_request_rejects_blank_message(message: str) -> None:
    with pytest.raises(ValidationError, match="message"):
        FetchRunRequest(message=message)


def test_fetch_request_has_no_application_message_length_limit() -> None:
    message = "字" * 50_001

    assert FetchRunRequest(message=message).message == message


def test_fetch_decision_is_route_only() -> None:
    schema = TypeAdapter[FetchDecision](FetchDecision).json_schema()

    assert schema["properties"]["decision"]["const"] == "route"
    assert "oneOf" not in schema


def test_fetch_decision_parses_route() -> None:
    adapter = TypeAdapter[FetchDecision](FetchDecision)
    route = adapter.validate_python(
        {
            "decision": "route",
            "intent": {
                "document_type": "Balance_Sheet",
                "tag": "",
            },
        }
    )

    assert isinstance(route, RouteDecision)
    assert route.intent.document_type == "Balance_Sheet"
    assert route.intent.tag == ""


@pytest.mark.parametrize(
    "raw_output",
    [
        "not json",
        '```json\n{"document_type":"other","tag":""}\n```',
        '{"document_type":"other"}',
        '{"document_type":"other","tag":"","extra":true}',
        '{"document_type":1,"tag":""}',
        '[{"document_type":"other","tag":""}]',
    ],
)
def test_parse_intent_output_rejects_non_contract_text(raw_output: str) -> None:
    with pytest.raises(ValueError, match="intent output"):
        fetch_models.parse_intent_output(raw_output)


@pytest.mark.parametrize(
    ("raw_output", "expected_code"),
    [
        ("", "intent_output_empty"),
        ("not json", "intent_output_invalid_json"),
        (
            '```json\n{"document_type":"other","tag":""}\n```',
            "intent_output_invalid_json",
        ),
        ('{"document_type":"other"}', "intent_output_contract_mismatch"),
        (
            '{"document_type":"other","tag":"","extra":true}',
            "intent_output_contract_mismatch",
        ),
        ('{"document_type":1,"tag":""}', "intent_output_contract_mismatch"),
        (
            '[{"document_type":"other","tag":""}]',
            "intent_output_contract_mismatch",
        ),
    ],
)
def test_parse_intent_output_classifies_failures(
    raw_output: str,
    expected_code: str,
) -> None:
    with pytest.raises(ValueError) as caught:
        fetch_models.parse_intent_output(raw_output)

    assert getattr(caught.value, "code", None) == expected_code


def test_parse_intent_output_wraps_original_classification_as_route() -> None:
    raw_output = '{"document_type":"Future_Document","tag":"未来标签"}'

    decision = fetch_models.parse_intent_output(raw_output)

    assert decision.model_dump() == {
        "decision": "route",
        "intent": {
            "document_type": "Future_Document",
            "tag": "未来标签",
        },
    }


def test_route_decision_rejects_legacy_selected_skill_id() -> None:
    with pytest.raises(ValidationError, match="selected_skill_id"):
        RouteDecision.model_validate(
            {
                "decision": "route",
                "selected_skill_id": "balance-sheet-extraction",
                "intent": {
                    "document_type": "Balance_Sheet",
                    "tag": "",
                },
            }
        )


@pytest.mark.parametrize(
    ("legacy_field", "legacy_value"),
    [("document_payload", {"legacy": True}), ("document_text", "有效材料")],
)
def test_fetch_request_rejects_legacy_document_fields(
    legacy_field: str,
    legacy_value: object,
) -> None:
    with pytest.raises(ValidationError, match=legacy_field):
        FetchRunRequest.model_validate(
            {
                "message": "提取",
                legacy_field: legacy_value,
            }
        )


def test_fetch_business_result_is_string_only() -> None:
    adapter = TypeAdapter[FetchBusinessResult](FetchBusinessResult)

    assert adapter.validate_python("原始文本结果") == "原始文本结果"
    with pytest.raises(ValidationError):
        adapter.validate_python({"status": "success"})
