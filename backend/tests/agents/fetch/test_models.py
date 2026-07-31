from collections import UserDict, deque
from decimal import Decimal
from typing import cast

import pytest
from pydantic import TypeAdapter, ValidationError

from app.agents.fetch.models import (
    AccountStatementResult,
    AmountField,
    BoundingBox,
    FetchBusinessResult,
    FetchRunRequest,
    FinancialStatementResult,
    IntentResult,
    MaterialType,
    OtherMaterialResult,
    OtherTag,
    StatementPeriod,
    ValidationCheck,
    ValidationSummary,
)


def _financial_statement_data() -> dict[str, object]:
    return {
        "result_kind": "financial_statement",
        "document_type": MaterialType.BALANCE_SHEET,
        "report_info": [],
        "periods": [
            {
                "report_year": "2023",
                "report_date": "2023-12-31",
                "fields": [],
            }
        ],
        "confidence_score": 95,
    }


def _account_statement_data() -> dict[str, object]:
    return {
        "result_kind": "account_statement",
        "document_type": MaterialType.BANK_STATEMENT,
        "metadata": [],
        "columns": ["交易日期"],
        "transactions": [],
        "confidence_score": 95,
    }


def _other_material_data() -> dict[str, object]:
    return {
        "result_kind": "other_material",
        "tags": [OtherTag.FINANCIAL_INFORMATION],
        "summary": "材料摘要",
        "sections": [],
    }


def _document_payload_value_schema() -> dict[str, object]:
    schema = FetchRunRequest.model_json_schema()
    properties = cast(dict[str, dict[str, object]], schema["properties"])
    payload_schema = properties["document_payload"]
    branches = cast(list[dict[str, object]], payload_schema["anyOf"])
    assert {branch["type"] for branch in branches} == {"object", "array"}

    value_refs = {
        cast(
            str,
            cast(
                dict[str, object],
                branch.get("additionalProperties", branch.get("items")),
            )["$ref"],
        )
        for branch in branches
    }
    assert len(value_refs) == 1
    definition_name = value_refs.pop().rsplit("/", maxsplit=1)[-1]
    definitions = cast(dict[str, dict[str, object]], schema["$defs"])
    return definitions[definition_name]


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


@pytest.mark.parametrize(
    "tag",
    [OtherTag.FINANCIAL_INFORMATION, "财务信息"],
)
def test_raw_other_intent_accepts_typed_or_string_tag(tag: OtherTag | str) -> None:
    result = IntentResult.model_validate(
        {
            "document_type": "other",
            "tags": [tag],
            "confidence": 0.9,
            "reason_summary": "材料不属于已支持的标准报表或流水类型",
        }
    )

    assert result.tags == [OtherTag.FINANCIAL_INFORMATION]
    assert result.reason_summary == "材料不属于已支持的标准报表或流水类型"


def test_missing_intent_document_type_reports_document_type() -> None:
    with pytest.raises(ValidationError) as error:
        IntentResult.model_validate(
            {
                "tags": [OtherTag.FINANCIAL_INFORMATION],
                "confidence": 0.9,
                "reason_summary": "公开分类依据",
            }
        )

    assert {item["loc"] for item in error.value.errors()} == {("document_type",)}


def test_invalid_intent_document_type_reports_document_type() -> None:
    with pytest.raises(ValidationError) as error:
        IntentResult.model_validate(
            {
                "document_type": "Unsupported_Statement",
                "tags": [OtherTag.FINANCIAL_INFORMATION],
                "confidence": 0.9,
                "reason_summary": "公开分类依据",
            }
        )

    assert {item["loc"] for item in error.value.errors()} == {("document_type",)}


def test_intent_reason_summary_remains_required() -> None:
    with pytest.raises(ValidationError, match="reason_summary"):
        IntentResult.model_validate(
            {
                "document_type": MaterialType.BALANCE_SHEET,
                "confidence": 0.9,
            }
        )


def test_statement_period_rejects_duplicate_field_ids() -> None:
    field = AmountField(
        field_id="Total_Assets",
        label="资产合计",
        row_no="0038",
        section="balance_sheet_reconciliation",
        calculation_role="total",
        value=Decimal("100.00"),
        confidence=99,
        bbox=BoundingBox((0, 0, 10, 10)),
    )
    with pytest.raises(ValidationError, match="duplicate field_id"):
        StatementPeriod(report_year="2023", report_date="2023-12-31", fields=[field, field])


def test_fetch_request_accepts_object_or_array_but_not_scalar() -> None:
    assert FetchRunRequest(message="提取", document_payload=[]).document_payload == []
    assert FetchRunRequest(message="提取", document_payload={}).document_payload == {}
    with pytest.raises(ValidationError):
        FetchRunRequest.model_validate(
            {"message": "提取", "document_payload": "raw text"}
        )


@pytest.mark.parametrize(
    "payload",
    [
        ({"value": 1},),
        {float("nan")},
        deque([{"value": 1}]),
        ({"nested": [float("inf")]} for _ in range(1)),
    ],
    ids=["tuple", "set-with-nan", "deque", "generator-with-inf"],
)
def test_fetch_request_rejects_non_object_or_array_python_payloads(
    payload: object,
) -> None:
    with pytest.raises(ValidationError):
        FetchRunRequest.model_validate(
            {"message": "提取", "document_payload": payload}
        )


@pytest.mark.parametrize("payload", ["{}", "[]"], ids=["object", "array"])
def test_fetch_request_accepts_json_object_or_array_payload(payload: str) -> None:
    request = FetchRunRequest.model_validate_json(
        f'{{"message":"提取","document_payload":{payload}}}'
    )

    assert request.document_payload in ({}, [])


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_fetch_request_rejects_non_finite_numbers_in_nested_json_payload(
    token: str,
) -> None:
    payload = (
        '{"message":"提取","document_payload":{"nested":[{"value":'
        f"{token}"
        "}]}}"
    )

    with pytest.raises(ValidationError, match="finite"):
        FetchRunRequest.model_validate_json(payload)


@pytest.mark.parametrize(
    "value",
    [
        Decimal("1.2"),
        b"raw bytes",
        (1, 2),
        {1, 2},
        deque([1, 2]),
        (value for value in (1, 2)),
    ],
    ids=["decimal", "bytes", "tuple", "set", "deque", "generator"],
)
def test_fetch_request_preserves_json_value_input_boundary(value: object) -> None:
    with pytest.raises(ValidationError, match="valid.*JSON value"):
        FetchRunRequest.model_validate(
            {"message": "提取", "document_payload": {"value": value}}
        )


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_fetch_request_rejects_nested_non_finite_python_values(value: float) -> None:
    with pytest.raises(ValidationError, match="finite"):
        FetchRunRequest.model_validate(
            {
                "message": "提取",
                "document_payload": {"nested": [{"value": value}]},
            }
        )


def test_fetch_request_schema_has_no_overlapping_numeric_one_of() -> None:
    value_schema = _document_payload_value_schema()
    one_of = cast(list[dict[str, object]], value_schema.get("oneOf", []))
    branch_types = {branch.get("type") for branch in one_of}

    assert not {"integer", "number"}.issubset(branch_types)


def test_fetch_request_schema_expresses_every_nested_json_value_kind() -> None:
    assert _document_payload_value_schema() == {}

    values: list[object] = [1, 1.5, True, "text", None, {}, []]
    request = FetchRunRequest.model_validate(
        {
            "message": "提取",
            "document_payload": {"values": values},
        }
    )

    assert request.document_payload == {"values": values}


def test_bounding_box_requires_ordered_coordinates() -> None:
    assert BoundingBox.model_validate([0, 1, 10, 20]).root == (0, 1, 10, 20)

    with pytest.raises(ValidationError, match="bbox coordinates must be ordered"):
        BoundingBox.model_validate([10, 1, 0, 20])


@pytest.mark.parametrize(
    "coordinates",
    [
        (float("nan"), 0, 1, 1),
        (0, 0, float("inf"), 1),
        (float("-inf"), 0, 0, 1),
    ],
)
def test_bounding_box_rejects_non_finite_coordinates(
    coordinates: tuple[float, float, float, float],
) -> None:
    with pytest.raises(ValidationError, match="finite"):
        BoundingBox(coordinates)


def test_business_results_have_no_platform_metadata() -> None:
    forbidden = {"run_id", "trace_url", "logfire_url", "token_usage", "duration_ms"}
    assert forbidden.isdisjoint(FinancialStatementResult.model_fields)
    assert forbidden.isdisjoint(AccountStatementResult.model_fields)
    assert forbidden.isdisjoint(OtherMaterialResult.model_fields)


@pytest.mark.parametrize(
    ("model", "data", "field", "invalid_value"),
    [
        (
            FinancialStatementResult,
            _financial_statement_data(),
            "document_type",
            MaterialType.BANK_STATEMENT,
        ),
        (
            AccountStatementResult,
            _account_statement_data(),
            "document_type",
            MaterialType.BALANCE_SHEET,
        ),
        (
            OtherMaterialResult,
            _other_material_data(),
            "document_type",
            MaterialType.INCOME_STATEMENT,
        ),
        (
            FinancialStatementResult,
            _financial_statement_data(),
            "status",
            "failed",
        ),
        (
            AccountStatementResult,
            _account_statement_data(),
            "status",
            "partial",
        ),
        (
            OtherMaterialResult,
            _other_material_data(),
            "status",
            "skipped",
        ),
    ],
)
def test_business_result_document_types_and_statuses_are_finite(
    model: type[
        FinancialStatementResult | AccountStatementResult | OtherMaterialResult
    ],
    data: dict[str, object],
    field: str,
    invalid_value: object,
) -> None:
    invalid_data = {**data, field: invalid_value}

    with pytest.raises(ValidationError, match=field):
        model.model_validate(invalid_data)


def test_fetch_business_result_schema_is_a_discriminated_union() -> None:
    adapter = TypeAdapter[FetchBusinessResult](FetchBusinessResult)
    schema = adapter.json_schema()

    assert schema["discriminator"]["propertyName"] == "result_kind"
    assert len(schema["oneOf"]) == 3
    assert {
        "FinancialStatementResult",
        "AccountStatementResult",
        "OtherMaterialResult",
    }.issubset(schema["$defs"])
    for definition_name in (
        "FinancialStatementResult",
        "AccountStatementResult",
        "OtherMaterialResult",
    ):
        assert "result_kind" in schema["$defs"][definition_name]["required"]


def test_fetch_business_result_parses_all_tagged_branches() -> None:
    adapter = TypeAdapter[FetchBusinessResult](FetchBusinessResult)

    assert isinstance(
        adapter.validate_python(_financial_statement_data()),
        FinancialStatementResult,
    )
    assert isinstance(
        adapter.validate_python(_account_statement_data()),
        AccountStatementResult,
    )
    assert isinstance(
        adapter.validate_python(_other_material_data()),
        OtherMaterialResult,
    )


def test_fetch_business_result_rejects_missing_discriminator() -> None:
    adapter = TypeAdapter[FetchBusinessResult](FetchBusinessResult)
    data = _financial_statement_data()
    data.pop("result_kind")

    with pytest.raises(ValidationError) as error:
        adapter.validate_python(data)

    assert error.value.errors()[0]["type"] == "union_tag_not_found"


def test_validation_summary_has_explicit_decimal_and_missing_field_contract() -> None:
    check = ValidationCheck(
        name="assets_equal_liabilities_and_equity",
        status="failed",
        expected=Decimal("100.00"),
        actual=Decimal("99.89"),
        difference=Decimal("0.11"),
        missing_fields=["Total_Equity"],
    )
    summary = ValidationSummary(
        status="partial",
        checks=[check],
        missing_fields=["Total_Equity"],
    )

    assert summary.status == "partial"
    assert summary.checks[0].difference == Decimal("0.11")
    assert summary.checks[0].expected == Decimal("100.00")
    assert summary.checks[0].actual == Decimal("99.89")
    assert summary.missing_fields == ["Total_Equity"]


@pytest.mark.parametrize("status", ["success", "warning", "partial"])
def test_validation_check_rejects_unknown_status(status: str) -> None:
    with pytest.raises(ValidationError, match="status"):
        ValidationCheck.model_validate({"name": "check", "status": status})


@pytest.mark.parametrize("status", ["success", "warning", "skipped"])
def test_validation_summary_rejects_unknown_status(status: str) -> None:
    with pytest.raises(ValidationError, match="status"):
        ValidationSummary.model_validate({"status": status, "checks": []})
