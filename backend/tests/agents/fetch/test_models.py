from collections import UserDict

import pytest
from pydantic import TypeAdapter, ValidationError

from app.agents.fetch.models import (
    DirectAnswerReason,
    FetchBusinessResult,
    FetchDecision,
    FetchRunRequest,
    IntentResult,
    MaterialType,
    ModelDirectAnswerResult,
    OtherTag,
    RespondDecision,
    RouteDecision,
    ThinkingLevel,
)


def test_intent_tags_are_only_allowed_for_other() -> None:
    with pytest.raises(ValidationError, match="tags"):
        IntentResult.model_validate(
            {
                "document_type": MaterialType.BALANCE_SHEET,
                "tags": ["财务信息"],
                "confidence": 0.9,
                "reason_summary": "材料属于资产负债表",
            }
        )


def test_intent_tags_cannot_bypass_validation_with_mapping_input() -> None:
    with pytest.raises(ValidationError, match="tags"):
        IntentResult.model_validate(
            UserDict(
                {
                    "document_type": MaterialType.BALANCE_SHEET,
                    "tags": [OtherTag.FINANCIAL_INFORMATION],
                    "confidence": 0.9,
                    "reason_summary": "材料属于资产负债表",
                }
            )
        )


@pytest.mark.parametrize("tag", [OtherTag.FINANCIAL_INFORMATION, "财务信息"])
def test_other_intent_accepts_typed_or_string_tag(tag: OtherTag | str) -> None:
    result = IntentResult.model_validate(
        {
            "document_type": "other",
            "tags": [tag],
            "confidence": 0.9,
            "reason_summary": "其他材料",
        }
    )

    assert result.tags == [OtherTag.FINANCIAL_INFORMATION]


@pytest.mark.parametrize(
    "document_text",
    ["普通材料文本", "# Markdown 标题\n\n材料正文", '{"rows":[1,2,3]}'],
)
def test_fetch_request_accepts_any_document_text(document_text: str) -> None:
    request = FetchRunRequest(message="提取", document_text=document_text)

    assert request.document_text == document_text
    assert request.thinking_level is ThinkingLevel.LOW


@pytest.mark.parametrize("message", ["", "   ", "\u2003\t\r\n"])
def test_fetch_request_rejects_blank_message(message: str) -> None:
    with pytest.raises(ValidationError, match="message"):
        FetchRunRequest(message=message, document_text="有效材料")


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({}, None),
        ({"document_text": None}, None),
        ({"document_text": ""}, ""),
        ({"document_text": "   "}, "   "),
    ],
)
def test_fetch_request_allows_missing_null_or_blank_document_text(
    payload: dict[str, object],
    expected: str | None,
) -> None:
    request = FetchRunRequest.model_validate({"message": "你好", **payload})

    assert request.document_text == expected


def test_fetch_request_has_no_application_message_length_limit() -> None:
    message = "字" * 50_001

    assert FetchRunRequest(message=message).message == message


def test_fetch_decision_is_a_discriminated_union() -> None:
    schema = TypeAdapter[FetchDecision](FetchDecision).json_schema()

    assert schema["discriminator"]["propertyName"] == "decision"
    assert len(schema["oneOf"]) == 2


def test_fetch_decision_respond_reason_excludes_router_only_reason() -> None:
    schema = TypeAdapter[FetchDecision](FetchDecision).json_schema()
    response_ref = schema["$defs"]["RespondDecision"]["properties"]["response"]["$ref"]
    response_name = response_ref.rsplit("/", maxsplit=1)[-1]
    reason_schema = schema["$defs"][response_name]["properties"]["reason"]
    if reason_ref := reason_schema.get("$ref"):
        reason_name = reason_ref.rsplit("/", maxsplit=1)[-1]
        reason_schema = schema["$defs"][reason_name]

    assert set(reason_schema["enum"]) == {"chat", "missing_document", "out_of_scope"}


def test_fetch_decision_parses_route_and_direct_answer() -> None:
    adapter = TypeAdapter[FetchDecision](FetchDecision)
    route = adapter.validate_python(
        {
            "decision": "route",
            "intent": {
                "document_type": "Balance_Sheet",
                "confidence": 0.99,
                "reason_summary": "资产负债表",
            },
        }
    )
    respond = adapter.validate_python(
        {
            "decision": "respond",
            "response": {
                "reason": "chat",
                "answer": "我可以帮助识别并提取材料。",
            },
        }
    )

    assert isinstance(route, RouteDecision)
    assert route.intent.document_type is MaterialType.BALANCE_SHEET
    assert isinstance(respond, RespondDecision)
    assert isinstance(respond.response, ModelDirectAnswerResult)


def test_model_respond_decision_rejects_router_only_unsupported_reason() -> None:
    with pytest.raises(ValidationError, match="unsupported_material"):
        RespondDecision.model_validate(
            {
                "response": {
                    "reason": DirectAnswerReason.UNSUPPORTED_MATERIAL,
                    "answer": "当前未配置该材料类型",
                }
            }
        )


def test_fetch_request_no_longer_accepts_document_payload() -> None:
    with pytest.raises(ValidationError, match="document_payload"):
        FetchRunRequest.model_validate(
            {
                "message": "提取",
                "document_text": "有效材料",
                "document_payload": {"legacy": True},
            }
        )


def test_fetch_business_result_is_generic_json_object_or_string() -> None:
    adapter = TypeAdapter[FetchBusinessResult](FetchBusinessResult)
    json_result = {"status": "success", "arbitrary": {"future_skill": True}}

    assert adapter.validate_python(json_result) == json_result
    assert adapter.validate_python("原始文本结果") == "原始文本结果"
    with pytest.raises(ValidationError):
        adapter.validate_python(["顶层数组不在合同内"])
