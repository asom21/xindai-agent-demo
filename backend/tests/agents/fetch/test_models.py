from decimal import Decimal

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
        "document_type": MaterialType.BANK_STATEMENT,
        "metadata": [],
        "columns": ["交易日期"],
        "transactions": [],
        "confidence_score": 95,
    }


def _other_material_data() -> dict[str, object]:
    return {
        "tags": [OtherTag.FINANCIAL_INFORMATION],
        "summary": "材料摘要",
        "sections": [],
    }


def test_intent_tags_are_only_allowed_for_other() -> None:
    with pytest.raises(ValidationError, match="tags"):
        IntentResult.model_validate(
            {
                "document_type": MaterialType.BALANCE_SHEET,
                "tags": ["财务信息"],
                "confidence": 0.9,
            }
        )


def test_other_intent_accepts_typed_tags_and_public_reason_summary() -> None:
    result = IntentResult(
        document_type=MaterialType.OTHER,
        tags=[OtherTag.FINANCIAL_INFORMATION],
        confidence=0.9,
        reason_summary="材料不属于已支持的标准报表或流水类型",
    )

    assert result.tags == [OtherTag.FINANCIAL_INFORMATION]
    assert result.reason_summary == "材料不属于已支持的标准报表或流水类型"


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


def test_bounding_box_requires_ordered_coordinates() -> None:
    assert BoundingBox.model_validate([0, 1, 10, 20]).root == (0, 1, 10, 20)

    with pytest.raises(ValidationError, match="bbox coordinates must be ordered"):
        BoundingBox.model_validate([10, 1, 0, 20])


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
    financial_data = {"result_kind": "financial_statement", **_financial_statement_data()}
    assert isinstance(adapter.validate_python(financial_data), FinancialStatementResult)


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
