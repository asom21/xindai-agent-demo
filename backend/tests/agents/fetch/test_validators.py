from decimal import Decimal
from pathlib import Path
from typing import Literal

import pytest

from app.agents.fetch import validators as fetch_validators
from app.agents.fetch.models import (
    AccountStatementResult,
    AmountField,
    ExtractedSection,
    FinancialStatementResult,
    MaterialType,
    OtherMaterialResult,
    OtherTag,
    SourceField,
    StatementPeriod,
    TransactionRow,
    ValidationCheck,
)
from app.agents.fetch.validators import validate_balance_sheet

BALANCE_FIXED_COMPONENTS: tuple[tuple[str, str, int], ...] = (
    ("Monetary_Funds", "current_assets", 1),
    ("Trading_Financial_Assets", "current_assets", 1),
    ("Notes_Receivable", "current_assets", 1),
    ("Accounts_Receivable", "current_assets", 1),
    ("Prepayments", "current_assets", 1),
    ("Interest_Receivable", "current_assets", 1),
    ("Dividends_Receivable", "current_assets", 1),
    ("Other_Receivables", "current_assets", 1),
    ("Inventory", "current_assets", 1),
    ("Inventory_Depreciation_Reserve", "current_assets", -1),
    ("Net_Inventory", "current_assets", 1),
    ("Unsettled_Current_Asset_Loss_Profit", "current_assets", 1),
    ("Current_Matured_Noncurrent_Assets", "current_assets", 1),
    ("Other_Current_Assets", "current_assets", 1),
    ("Short_Term_Investment", "current_assets", 1),
    ("Available_Sale_Financial_Assets", "noncurrent_assets", 1),
    ("Long_Term_Investment", "noncurrent_assets", 1),
    ("Held_Maturity_Investment", "noncurrent_assets", 1),
    ("Long_Receivables", "noncurrent_assets", 1),
    ("Investment_Real_Estate", "noncurrent_assets", 1),
    ("Original_Fixed_Assets", "noncurrent_assets", 1),
    ("Accumulated_Depreciation", "noncurrent_assets", -1),
    ("Net_Fixed_Assets", "noncurrent_assets", 1),
    ("Construction_In_Progress", "noncurrent_assets", 1),
    ("Engineering_Materials", "noncurrent_assets", 1),
    ("Fixed_Assets_Cleanup", "noncurrent_assets", 1),
    ("Unsettled_Noncurrent_Asset_Loss_Profit", "noncurrent_assets", 1),
    ("Intangible_Assets", "noncurrent_assets", 1),
    ("Development_Expenditure", "noncurrent_assets", 1),
    ("Goodwill", "noncurrent_assets", 1),
    ("Long_Deferred_Expenses", "noncurrent_assets", 1),
    ("Deferred_Assets", "noncurrent_assets", 1),
    ("Other_Noncurrent_Assets", "noncurrent_assets", 1),
    ("Short_Term_Loans", "current_liabilities", 1),
    ("Trading_Financial_Liabilities", "current_liabilities", 1),
    ("Notes_Payable", "current_liabilities", 1),
    ("Accounts_Payable", "current_liabilities", 1),
    ("Advance_Receipts", "current_liabilities", 1),
    ("Employee_Payable", "current_liabilities", 1),
    ("Taxes_Payable", "current_liabilities", 1),
    ("Interest_Payable", "current_liabilities", 1),
    ("Dividends_Payable", "current_liabilities", 1),
    ("Other_Payables", "current_liabilities", 1),
    ("Current_Matured_Long_Liabilities", "current_liabilities", 1),
    ("Other_Current_Liabilities", "current_liabilities", 1),
    ("Long_Term_Loans", "noncurrent_liabilities", 1),
    ("Bonds_Payable", "noncurrent_liabilities", 1),
    ("Long_Payables", "noncurrent_liabilities", 1),
    ("Special_Payable", "noncurrent_liabilities", 1),
    ("Estimated_Liabilities", "noncurrent_liabilities", 1),
    ("Deferred_Income_Tax_Liability", "noncurrent_liabilities", 1),
    ("Other_Noncurrent_Liabilities", "noncurrent_liabilities", 1),
    ("Share_Capital", "equity", 1),
    ("Capital_Reserve", "equity", 1),
    ("Treasury_Stock", "equity", -1),
    ("Surplus_Reserve", "equity", 1),
    ("Undistributed_Profit", "equity", 1),
    ("Minority_Equity", "equity", 1),
)

SKILL_ROOT = Path(__file__).resolve().parents[3] / "skills" / "fetch"


def read_skill_field_contract(skill_directory: str) -> dict[str, tuple[str, str, int]]:
    skill_path = SKILL_ROOT / skill_directory / "SKILL.md"
    contracts: dict[str, tuple[str, str, int]] = {}
    for line in skill_path.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 7 or not cells[0].isdigit():
            continue
        field_id = cells[2]
        contracts[field_id] = (cells[4], cells[5], int(cells[6]))
    return contracts


def amount_field(
    field_id: str,
    value: str | None,
    *,
    section: str,
    calculation_role: str = "component",
    sign: int = 1,
) -> AmountField:
    return AmountField.model_validate(
        {
            "field_id": field_id,
            "label": field_id,
            "row_no": "",
            "section": section,
            "calculation_role": calculation_role,
            "sign": sign,
            "value": value,
            "confidence": 99,
        }
    )


def financial_result(
    document_type: Literal[
        MaterialType.BALANCE_SHEET,
        MaterialType.CASH_FLOW_STATEMENT,
        MaterialType.INCOME_STATEMENT,
    ],
    fields: list[AmountField],
    *,
    error_message: str | None = "保留提取阶段提示",
) -> FinancialStatementResult:
    return FinancialStatementResult(
        result_kind="financial_statement",
        document_type=document_type,
        report_info=[],
        periods=[StatementPeriod(report_year="2024", fields=fields)],
        confidence_score=99,
        error_message=error_message,
    )


def balance_sheet_fields() -> list[AmountField]:
    fields = [
        amount_field("Monetary_Funds", "40", section="current_assets"),
        amount_field("Inventory", "12", section="current_assets"),
        amount_field(
            "Inventory_Depreciation_Reserve",
            "2",
            section="current_assets",
            sign=-1,
        ),
        amount_field("Net_Inventory", "10", section="current_assets"),
        amount_field(
            "Total_Current_Assets",
            "50",
            section="current_assets",
            calculation_role="subtotal",
        ),
        amount_field("Long_Term_Investment", "20", section="noncurrent_assets"),
        amount_field("Original_Fixed_Assets", "35", section="noncurrent_assets"),
        amount_field(
            "Accumulated_Depreciation",
            "5",
            section="noncurrent_assets",
            sign=-1,
        ),
        amount_field("Net_Fixed_Assets", "30", section="noncurrent_assets"),
        amount_field(
            "Total_Noncurrent_Assets",
            "50",
            section="noncurrent_assets",
            calculation_role="subtotal",
        ),
        amount_field(
            "Total_Assets",
            "100",
            section="balance_sheet_reconciliation",
            calculation_role="total",
        ),
        amount_field("Short_Term_Loans", "20", section="current_liabilities"),
        amount_field("Accounts_Payable", "10", section="current_liabilities"),
        amount_field(
            "Total_Current_Liabilities",
            "30",
            section="current_liabilities",
            calculation_role="subtotal",
        ),
        amount_field("Long_Term_Loans", "10", section="noncurrent_liabilities"),
        amount_field("Bonds_Payable", "5", section="noncurrent_liabilities"),
        amount_field(
            "Total_Long_Liabilities",
            "15",
            section="noncurrent_liabilities",
            calculation_role="subtotal",
        ),
        amount_field("Long_Payables", "5", section="noncurrent_liabilities"),
        amount_field(
            "Total_Noncurrent_Liabilities",
            "20",
            section="noncurrent_liabilities",
            calculation_role="subtotal",
        ),
        amount_field(
            "Total_Liabilities",
            "50",
            section="balance_sheet_reconciliation",
            calculation_role="total",
        ),
        amount_field("Share_Capital", "40", section="equity"),
        amount_field("Treasury_Stock", "5", section="equity", sign=-1),
        amount_field("Undistributed_Profit", "15", section="equity"),
        amount_field(
            "Total_Equity",
            "50",
            section="equity",
            calculation_role="subtotal",
        ),
        amount_field(
            "Total_Liability_Equity",
            "100",
            section="balance_sheet_reconciliation",
            calculation_role="total",
        ),
        amount_field(
            "Unsettled_Guarantee_Balance",
            "999",
            section="other",
            calculation_role="memo",
        ),
    ]
    existing_ids = {field.field_id for field in fields}
    fields.extend(
        amount_field(field_id, "0", section=section, sign=sign)
        for field_id, section, sign in BALANCE_FIXED_COMPONENTS
        if field_id not in existing_ids
    )
    return fields


@pytest.fixture
def balanced_balance_sheet_result() -> FinancialStatementResult:
    return financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())


def replace_amount(
    result: FinancialStatementResult,
    field_id: str,
    value: str | None,
) -> FinancialStatementResult:
    periods: list[StatementPeriod] = []
    for period in result.periods:
        fields = [
            field.model_copy(update={"value": None if value is None else Decimal(value)})
            if field.field_id == field_id
            else field
            for field in period.fields
        ]
        periods.append(period.model_copy(update={"fields": fields}))
    return result.model_copy(update={"periods": periods})


def replace_amount_in_period(
    result: FinancialStatementResult,
    period_index: int,
    field_id: str,
    value: str,
) -> FinancialStatementResult:
    periods = list(result.periods)
    period = periods[period_index]
    fields = [
        field.model_copy(update={"value": Decimal(value)})
        if field.field_id == field_id
        else field
        for field in period.fields
    ]
    periods[period_index] = period.model_copy(update={"fields": fields})
    return result.model_copy(update={"periods": periods})


def duplicate_period(result: FinancialStatementResult) -> FinancialStatementResult:
    return result.model_copy(
        update={"periods": [result.periods[0], result.periods[0].model_copy()]}
    )


def remove_amount(
    result: FinancialStatementResult,
    field_id: str,
) -> FinancialStatementResult:
    return replace_amount(result, field_id, None)


def delete_amount_field(
    result: FinancialStatementResult,
    field_id: str,
) -> FinancialStatementResult:
    periods = [
        period.model_copy(
            update={
                "fields": [
                    field for field in period.fields if field.field_id != field_id
                ]
            }
        )
        for period in result.periods
    ]
    return result.model_copy(update={"periods": periods})


def replace_field_metadata(
    result: FinancialStatementResult,
    field_id: str,
    *,
    section: str | None = None,
    calculation_role: str | None = None,
    sign: int | None = None,
) -> FinancialStatementResult:
    periods: list[StatementPeriod] = []
    for period in result.periods:
        fields: list[AmountField] = []
        for field in period.fields:
            if field.field_id != field_id:
                fields.append(field)
                continue
            update: dict[str, object] = {}
            if section is not None:
                update["section"] = section
            if calculation_role is not None:
                update["calculation_role"] = calculation_role
            if sign is not None:
                update["sign"] = sign
            fields.append(field.model_copy(update=update))
        periods.append(period.model_copy(update={"fields": fields}))
    return result.model_copy(update={"periods": periods})


def values_by_period(result: FinancialStatementResult) -> list[list[Decimal | None]]:
    return [[field.value for field in period.fields] for period in result.periods]


def check_by_name(result: FinancialStatementResult, name: str) -> ValidationCheck:
    assert result.validation is not None
    matches = [
        check
        for check in result.validation.checks
        if check.name == name or check.name.endswith(f":{name}")
    ]
    assert len(matches) == 1
    return matches[0]


def test_balance_sheet_runs_eight_checks(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    validated = validate_balance_sheet(balanced_balance_sheet_result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 8
    assert validated.status == "success"
    assert validated.error_message == balanced_balance_sheet_result.error_message


def test_balance_sheet_fixture_contains_every_fixed_component(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    field_ids = {
        field.field_id for field in balanced_balance_sheet_result.periods[0].fields
    }

    assert {field_id for field_id, _, _ in BALANCE_FIXED_COMPONENTS} <= field_ids


def test_balance_canonical_contract_matches_real_skill() -> None:
    skill_contract = read_skill_field_contract("balance-sheet-extraction")
    fixed_contract = getattr(
        fetch_validators,
        "BALANCE_FIXED_FIELD_CONTRACT",
        None,
    )
    assert fixed_contract is not None

    formula_total_ids = {
        "Total_Current_Assets",
        "Total_Noncurrent_Assets",
        "Total_Assets",
        "Total_Current_Liabilities",
        "Total_Noncurrent_Liabilities",
        "Total_Liabilities",
        "Total_Equity",
        "Total_Liability_Equity",
    }
    expected = {
        field_id: contract
        for field_id, contract in skill_contract.items()
        if contract[1] == "component" or field_id in formula_total_ids
    }
    actual = {
        field_id: (contract.section, contract.calculation_role, contract.sign)
        for field_id, contract in fetch_validators.BALANCE_FIELD_CONTRACT.items()
    }
    fixed_actual = {
        field_id: (contract.section, contract.calculation_role, contract.sign)
        for field_id, contract in fixed_contract.items()
    }

    assert len(skill_contract) == 73
    assert sum(contract[1] == "component" for contract in skill_contract.values()) == 58
    assert "Total_Long_Liabilities" not in expected
    assert len(expected) == 66
    assert actual == expected
    assert fixed_actual == skill_contract


@pytest.mark.parametrize(
    (
        "field_id",
        "canonical_section",
        "canonical_role",
        "broken_section",
        "broken_sign",
    ),
    [
        (
            "Total_Long_Liabilities",
            "noncurrent_liabilities",
            "subtotal",
            "noncurrent_liabilities",
            1,
        ),
        (
            "Current_Assets_Header",
            "current_assets",
            "header",
            "current_assets",
            -1,
        ),
        (
            "Unsettled_Guarantee_Balance",
            "other",
            "memo",
            "current_assets",
            1,
        ),
    ],
)
def test_fixed_non_arithmetic_field_cannot_masquerade_as_dynamic_component(
    balanced_balance_sheet_result: FinancialStatementResult,
    field_id: str,
    canonical_section: str,
    canonical_role: str,
    broken_section: str,
    broken_sign: int,
) -> None:
    result = balanced_balance_sheet_result
    period = result.periods[0]
    if field_id not in {field.field_id for field in period.fields}:
        fixed_field = amount_field(
            field_id,
            None,
            section=canonical_section,
            calculation_role=canonical_role,
        )
        result = result.model_copy(
            update={
                "periods": [
                    period.model_copy(update={"fields": [*period.fields, fixed_field]})
                ]
            }
        )

    broken = replace_amount(result, field_id, "0")
    broken = replace_field_metadata(
        broken,
        field_id,
        section=broken_section,
        calculation_role="component",
        sign=broken_sign,
    )

    validated = validate_balance_sheet(broken)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert not any(check.status == "failed" for check in validated.validation.checks)
    assert any(
        check.status == "skipped" and field_id in check.missing_fields
        for check in validated.validation.checks
    )


def test_cash_canonical_contract_matches_real_skill() -> None:
    skill_contract = read_skill_field_contract("cash-flow-statement-extraction")
    expected = {
        field_id: contract
        for field_id, contract in skill_contract.items()
        if contract[1] != "header"
    }
    actual = {
        field_id: (contract.section, contract.calculation_role, contract.sign)
        for field_id, contract in fetch_validators.CASH_FIELD_CONTRACT.items()
    }

    assert len(skill_contract) == 36
    assert len(expected) == 33
    assert actual == expected


def test_income_canonical_contract_matches_real_skill() -> None:
    skill_contract = read_skill_field_contract("income-statement-extraction")
    expected = {
        field_id: contract
        for field_id, contract in skill_contract.items()
        if contract[1] in {"component", "subtotal", "total"}
    }
    actual = {
        field_id: (contract.section, contract.calculation_role, contract.sign)
        for field_id, contract in fetch_validators.INCOME_FIELD_CONTRACT.items()
    }

    assert len(skill_contract) == 24
    assert len(expected) == 16
    assert actual == expected


@pytest.mark.parametrize(
    ("field_id", "broken_value", "check_name"),
    [
        ("Total_Current_Assets", "50.11", "balance.total_current_assets"),
        ("Total_Noncurrent_Assets", "50.11", "balance.total_noncurrent_assets"),
        ("Total_Assets", "100.11", "balance.total_assets_from_sections"),
        (
            "Total_Current_Liabilities",
            "30.11",
            "balance.total_current_liabilities",
        ),
        (
            "Total_Noncurrent_Liabilities",
            "20.11",
            "balance.total_noncurrent_liabilities",
        ),
        ("Total_Liabilities", "50.11", "balance.total_liabilities"),
        ("Total_Equity", "50.11", "balance.total_equity"),
        (
            "Total_Liability_Equity",
            "100.11",
            "balance.assets_equal_liabilities_and_equity",
        ),
    ],
)
def test_each_balance_sheet_formula_can_fail(
    balanced_balance_sheet_result: FinancialStatementResult,
    field_id: str,
    broken_value: str,
    check_name: str,
) -> None:
    broken = replace_amount(balanced_balance_sheet_result, field_id, broken_value)

    validated = validate_balance_sheet(broken)

    assert check_by_name(validated, check_name).status == "failed"


def test_absent_right_side_total_is_skipped(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    without_right_total = delete_amount_field(
        balanced_balance_sheet_result,
        "Total_Liability_Equity",
    )

    validated = validate_balance_sheet(without_right_total)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert validated.status == "validation_warning"
    assert len(validated.validation.checks) == 8
    check = check_by_name(
        validated,
        "balance.assets_equal_liabilities_and_equity",
    )
    assert check.status == "skipped"
    assert check.missing_fields == ["Total_Liability_Equity"]


def test_existing_right_side_total_with_none_is_skipped(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    missing_right_total = remove_amount(
        balanced_balance_sheet_result,
        "Total_Liability_Equity",
    )

    validated = validate_balance_sheet(missing_right_total)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert validated.status == "validation_warning"
    assert len(validated.validation.checks) == 8
    check = check_by_name(
        validated,
        "balance.assets_equal_liabilities_and_equity",
    )
    assert check.status == "skipped"
    assert check.missing_fields == ["Total_Liability_Equity"]


@pytest.mark.parametrize(
    ("total_assets", "right_total", "expected_actual", "expected_difference"),
    [
        ("100.11", "100.20", "100.20", "0.20"),
        ("100.20", "100.11", "100.20", "0.20"),
        ("100.00", "100.11", "100.11", "0.11"),
    ],
)
def test_balance_reconciliation_actual_matches_largest_difference_source(
    balanced_balance_sheet_result: FinancialStatementResult,
    total_assets: str,
    right_total: str,
    expected_actual: str,
    expected_difference: str,
) -> None:
    broken = replace_amount(balanced_balance_sheet_result, "Total_Assets", total_assets)
    broken = replace_amount(broken, "Total_Liability_Equity", right_total)

    validated = validate_balance_sheet(broken)

    check = check_by_name(
        validated,
        "balance.assets_equal_liabilities_and_equity",
    )
    assert check.status == "failed"
    assert check.expected == Decimal("100.00")
    assert check.actual == Decimal(expected_actual)
    assert check.difference == Decimal(expected_difference)
    assert check.actual is not None
    assert check.expected is not None
    assert abs(check.actual - check.expected) == check.difference


def test_right_side_total_with_wrong_contract_is_skipped(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    broken = replace_field_metadata(
        balanced_balance_sheet_result,
        "Total_Liability_Equity",
        sign=-1,
    )

    validated = validate_balance_sheet(broken)

    check = check_by_name(
        validated,
        "balance.assets_equal_liabilities_and_equity",
    )
    assert check.status == "skipped"
    assert check.missing_fields == ["Total_Liability_Equity"]


def test_ten_cents_difference_passes(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    broken = replace_amount(balanced_balance_sheet_result, "Total_Assets", "100.10")

    validated = validate_balance_sheet(broken)

    assert check_by_name(validated, "balance.total_assets_from_sections").status == "passed"


def test_difference_over_ten_cents_keeps_data_and_marks_warning(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    before = values_by_period(balanced_balance_sheet_result)
    broken = replace_amount(balanced_balance_sheet_result, "Total_Assets", "100.11")

    validated = validate_balance_sheet(broken)

    assert validated.status == "validation_warning"
    assert validated.validation is not None
    assert validated.validation.status == "failed"
    assert any(
        check.difference == Decimal("0.11") for check in validated.validation.checks
    )
    assert values_by_period(balanced_balance_sheet_result) == before
    assert values_by_period(validated) == values_by_period(broken)


def test_missing_target_and_operand_are_skipped_not_treated_as_zero(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    missing_target = remove_amount(
        balanced_balance_sheet_result,
        "Total_Current_Assets",
    )
    missing_operand = remove_amount(missing_target, "Share_Capital")

    validated = validate_balance_sheet(missing_operand)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert validated.status == "validation_warning"
    target_check = check_by_name(validated, "balance.total_current_assets")
    assert target_check.status == "skipped"
    assert target_check.actual is None
    assert "Total_Current_Assets" in target_check.missing_fields
    operand_check = check_by_name(validated, "balance.total_equity")
    assert operand_check.status == "skipped"
    assert "Share_Capital" in operand_check.missing_fields
    assert validated.validation.missing_fields == [
        "Total_Current_Assets",
        "Share_Capital",
    ]


def test_inventory_net_value_is_not_double_counted(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    validated = validate_balance_sheet(balanced_balance_sheet_result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_inventory_gross_and_reserve_are_used_when_net_is_missing(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    without_net = remove_amount(balanced_balance_sheet_result, "Net_Inventory")

    validated = validate_balance_sheet(without_net)

    assert check_by_name(validated, "balance.total_current_assets").status == "passed"


def test_inventory_net_value_does_not_require_gross_or_reserve(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    without_gross = delete_amount_field(balanced_balance_sheet_result, "Inventory")
    without_family = delete_amount_field(
        without_gross,
        "Inventory_Depreciation_Reserve",
    )

    validated = validate_balance_sheet(without_family)

    assert check_by_name(validated, "balance.total_current_assets").status == "passed"


def test_fixed_asset_net_value_is_not_double_counted(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    validated = validate_balance_sheet(balanced_balance_sheet_result)

    assert check_by_name(validated, "balance.total_noncurrent_assets").status == "passed"


def test_fixed_asset_gross_and_depreciation_are_used_when_net_is_missing(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    without_net = remove_amount(balanced_balance_sheet_result, "Net_Fixed_Assets")

    validated = validate_balance_sheet(without_net)

    assert check_by_name(validated, "balance.total_noncurrent_assets").status == "passed"


def test_fixed_asset_net_value_does_not_require_gross_or_depreciation(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    without_gross = delete_amount_field(
        balanced_balance_sheet_result,
        "Original_Fixed_Assets",
    )
    without_family = delete_amount_field(
        without_gross,
        "Accumulated_Depreciation",
    )

    validated = validate_balance_sheet(without_family)

    assert check_by_name(validated, "balance.total_noncurrent_assets").status == "passed"


@pytest.mark.parametrize(
    ("net_id", "fallback_id", "check_name", "missing_mode"),
    [
        (
            "Net_Inventory",
            "Inventory",
            "balance.total_current_assets",
            "deleted",
        ),
        (
            "Net_Inventory",
            "Inventory",
            "balance.total_current_assets",
            "none",
        ),
        (
            "Net_Inventory",
            "Inventory_Depreciation_Reserve",
            "balance.total_current_assets",
            "deleted",
        ),
        (
            "Net_Inventory",
            "Inventory_Depreciation_Reserve",
            "balance.total_current_assets",
            "none",
        ),
        (
            "Net_Fixed_Assets",
            "Original_Fixed_Assets",
            "balance.total_noncurrent_assets",
            "deleted",
        ),
        (
            "Net_Fixed_Assets",
            "Original_Fixed_Assets",
            "balance.total_noncurrent_assets",
            "none",
        ),
        (
            "Net_Fixed_Assets",
            "Accumulated_Depreciation",
            "balance.total_noncurrent_assets",
            "deleted",
        ),
        (
            "Net_Fixed_Assets",
            "Accumulated_Depreciation",
            "balance.total_noncurrent_assets",
            "none",
        ),
    ],
)
def test_balance_net_fallback_requires_each_gross_component(
    balanced_balance_sheet_result: FinancialStatementResult,
    net_id: str,
    fallback_id: str,
    check_name: str,
    missing_mode: str,
) -> None:
    without_net = remove_amount(balanced_balance_sheet_result, net_id)
    if missing_mode == "deleted":
        broken = delete_amount_field(without_net, fallback_id)
    else:
        broken = remove_amount(without_net, fallback_id)

    validated = validate_balance_sheet(broken)

    check = check_by_name(validated, check_name)
    assert check.status == "skipped"
    assert fallback_id in check.missing_fields


def test_deleted_fixed_component_cannot_be_hidden_by_adjusting_subtotals(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    broken = delete_amount_field(balanced_balance_sheet_result, "Monetary_Funds")
    for field_id, value in (
        ("Total_Current_Assets", "10"),
        ("Total_Assets", "60"),
        ("Undistributed_Profit", "-25"),
        ("Total_Equity", "10"),
        ("Total_Liability_Equity", "60"),
    ):
        broken = replace_amount(broken, field_id, value)

    validated = validate_balance_sheet(broken)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert not any(check.status == "failed" for check in validated.validation.checks)
    check = check_by_name(validated, "balance.total_current_assets")
    assert check.status == "skipped"
    assert check.missing_fields == ["Monetary_Funds"]


@pytest.mark.parametrize(
    ("field_id", "metadata"),
    [
        ("Trading_Financial_Assets", {"calculation_role": "memo"}),
        ("Notes_Receivable", {"section": "other"}),
    ],
)
def test_fixed_component_with_wrong_metadata_is_skipped(
    balanced_balance_sheet_result: FinancialStatementResult,
    field_id: str,
    metadata: dict[str, str],
) -> None:
    broken = replace_field_metadata(
        balanced_balance_sheet_result,
        field_id,
        section=metadata.get("section"),
        calculation_role=metadata.get("calculation_role"),
    )

    validated = validate_balance_sheet(broken)

    check = check_by_name(validated, "balance.total_current_assets")
    assert check.status == "skipped"
    assert field_id in check.missing_fields


def test_new_standard_component_participates_by_section(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    contract_asset = amount_field("Contract_Assets", "10", section="current_assets")
    period = balanced_balance_sheet_result.periods[0]
    expanded = balanced_balance_sheet_result.model_copy(
        update={
            "periods": [
                period.model_copy(update={"fields": [*period.fields, contract_asset]})
            ]
        }
    )
    for field_id, value in (
        ("Total_Current_Assets", "60"),
        ("Total_Assets", "110"),
        ("Undistributed_Profit", "25"),
        ("Total_Equity", "60"),
        ("Total_Liability_Equity", "110"),
    ):
        expanded = replace_amount(expanded, field_id, value)

    validated = validate_balance_sheet(expanded)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_headers_subtotals_totals_and_memos_do_not_join_section_sums(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    period = balanced_balance_sheet_result.periods[0]
    ignored_fields = [
        amount_field(
            "Current_Assets_Header",
            "900",
            section="current_assets",
            calculation_role="header",
        ),
        amount_field(
            "Current_Assets_Memo",
            "800",
            section="current_assets",
            calculation_role="memo",
        ),
        amount_field(
            "Current_Assets_Total_Copy",
            "700",
            section="current_assets",
            calculation_role="total",
        ),
    ]
    expanded = balanced_balance_sheet_result.model_copy(
        update={
            "periods": [
                period.model_copy(update={"fields": [*period.fields, *ignored_fields]})
            ]
        }
    )

    validated = validate_balance_sheet(expanded)

    assert check_by_name(validated, "balance.total_current_assets").status == "passed"


def test_negative_deduction_is_not_reversed_again(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    negative_treasury_stock = replace_amount(
        balanced_balance_sheet_result,
        "Treasury_Stock",
        "-5",
    )

    validated = validate_balance_sheet(negative_treasury_stock)

    assert check_by_name(validated, "balance.total_equity").status == "passed"


def cash_flow_fields() -> list[AmountField]:
    return [
        amount_field("Cash_From_Sales_Goods", "100", section="operating_cash_flow"),
        amount_field("Tax_Refund_Cash", "20", section="operating_cash_flow"),
        amount_field(
            "Other_Operating_Inflow_Cash",
            "10",
            section="operating_cash_flow",
        ),
        amount_field(
            "Total_Operating_Inflow",
            "130",
            section="operating_cash_flow",
            calculation_role="subtotal",
        ),
        amount_field(
            "Cash_Paid_For_Purchase",
            "30",
            section="operating_cash_flow",
        ),
        amount_field(
            "Cash_Paid_For_Employees",
            "20",
            section="operating_cash_flow",
        ),
        amount_field("Taxes_Paid_Cash", "10", section="operating_cash_flow"),
        amount_field(
            "Other_Operating_Outflow_Cash",
            "10",
            section="operating_cash_flow",
        ),
        amount_field(
            "Total_Operating_Outflow",
            "70",
            section="operating_cash_flow",
            calculation_role="subtotal",
            sign=-1,
        ),
        amount_field(
            "Net_Operating_Cash_Flow",
            "60",
            section="operating_cash_flow",
            calculation_role="total",
        ),
        amount_field(
            "Cash_From_Investment_Recovery",
            "40",
            section="investing_cash_flow",
        ),
        amount_field(
            "Cash_From_Investment_Income",
            "10",
            section="investing_cash_flow",
        ),
        amount_field(
            "Cash_From_Noncurrent_Asset_Disposal",
            "5",
            section="investing_cash_flow",
        ),
        amount_field(
            "Cash_From_Subsidiary_Disposal",
            "3",
            section="investing_cash_flow",
        ),
        amount_field(
            "Other_Investment_Inflow_Cash",
            "2",
            section="investing_cash_flow",
        ),
        amount_field(
            "Total_Investment_Inflow",
            "60",
            section="investing_cash_flow",
            calculation_role="subtotal",
        ),
        amount_field(
            "Cash_Paid_For_Noncurrent_Asset",
            "20",
            section="investing_cash_flow",
        ),
        amount_field(
            "Cash_Paid_For_Investment",
            "10",
            section="investing_cash_flow",
        ),
        amount_field(
            "Cash_Paid_For_Subsidiary_Acquisition",
            "5",
            section="investing_cash_flow",
        ),
        amount_field(
            "Other_Investment_Outflow_Cash",
            "5",
            section="investing_cash_flow",
        ),
        amount_field(
            "Total_Investment_Outflow",
            "40",
            section="investing_cash_flow",
            calculation_role="subtotal",
            sign=-1,
        ),
        amount_field(
            "Net_Investment_Cash_Flow",
            "20",
            section="investing_cash_flow",
            calculation_role="total",
        ),
        amount_field(
            "Cash_From_Capital_Injection",
            "50",
            section="financing_cash_flow",
        ),
        amount_field(
            "Cash_From_Loan_Borrowing",
            "30",
            section="financing_cash_flow",
        ),
        amount_field(
            "Other_Financing_Inflow_Cash",
            "20",
            section="financing_cash_flow",
        ),
        amount_field(
            "Total_Financing_Inflow",
            "100",
            section="financing_cash_flow",
            calculation_role="subtotal",
        ),
        amount_field(
            "Cash_Paid_For_Debt_Repayment",
            "30",
            section="financing_cash_flow",
        ),
        amount_field(
            "Cash_Paid_For_Dividend_Interest",
            "10",
            section="financing_cash_flow",
        ),
        amount_field(
            "Other_Financing_Outflow_Cash",
            "10",
            section="financing_cash_flow",
        ),
        amount_field(
            "Total_Financing_Outflow",
            "50",
            section="financing_cash_flow",
            calculation_role="subtotal",
            sign=-1,
        ),
        amount_field(
            "Net_Financing_Cash_Flow",
            "50",
            section="financing_cash_flow",
            calculation_role="total",
        ),
        amount_field("Exchange_Rate_Effect", "-5", section="cash_reconciliation"),
        amount_field(
            "Net_Increase_Cash_Equivalent",
            "125",
            section="cash_reconciliation",
            calculation_role="total",
        ),
    ]


@pytest.fixture
def balanced_cash_flow_result() -> FinancialStatementResult:
    return financial_result(MaterialType.CASH_FLOW_STATEMENT, cash_flow_fields())


def test_cash_flow_runs_ten_checks(
    balanced_cash_flow_result: FinancialStatementResult,
) -> None:
    validated = fetch_validators.validate_cash_flow_statement(
        balanced_cash_flow_result
    )

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 10


@pytest.mark.parametrize(
    ("field_id", "broken_value", "check_name"),
    [
        ("Total_Operating_Inflow", "130.11", "cash.total_operating_inflow"),
        ("Total_Operating_Outflow", "70.11", "cash.total_operating_outflow"),
        ("Net_Operating_Cash_Flow", "60.11", "cash.net_operating_cash_flow"),
        ("Total_Investment_Inflow", "60.11", "cash.total_investment_inflow"),
        ("Total_Investment_Outflow", "40.11", "cash.total_investment_outflow"),
        ("Net_Investment_Cash_Flow", "20.11", "cash.net_investment_cash_flow"),
        ("Total_Financing_Inflow", "100.11", "cash.total_financing_inflow"),
        ("Total_Financing_Outflow", "50.11", "cash.total_financing_outflow"),
        ("Net_Financing_Cash_Flow", "50.11", "cash.net_financing_cash_flow"),
        (
            "Net_Increase_Cash_Equivalent",
            "125.11",
            "cash.net_increase_cash_equivalent",
        ),
    ],
)
def test_each_cash_flow_formula_can_fail(
    balanced_cash_flow_result: FinancialStatementResult,
    field_id: str,
    broken_value: str,
    check_name: str,
) -> None:
    broken = replace_amount(balanced_cash_flow_result, field_id, broken_value)

    validated = fetch_validators.validate_cash_flow_statement(broken)

    assert check_by_name(validated, check_name).status == "failed"


def test_cash_outflows_accept_positive_business_amounts(
    balanced_cash_flow_result: FinancialStatementResult,
) -> None:
    validated = fetch_validators.validate_cash_flow_statement(
        balanced_cash_flow_result
    )

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_cash_outflows_accept_already_negative_amounts_without_double_reversal(
    balanced_cash_flow_result: FinancialStatementResult,
) -> None:
    negative_outflows = balanced_cash_flow_result
    for field_id in (
        "Cash_Paid_For_Purchase",
        "Cash_Paid_For_Employees",
        "Taxes_Paid_Cash",
        "Other_Operating_Outflow_Cash",
        "Total_Operating_Outflow",
        "Cash_Paid_For_Noncurrent_Asset",
        "Cash_Paid_For_Investment",
        "Cash_Paid_For_Subsidiary_Acquisition",
        "Other_Investment_Outflow_Cash",
        "Total_Investment_Outflow",
        "Cash_Paid_For_Debt_Repayment",
        "Cash_Paid_For_Dividend_Interest",
        "Other_Financing_Outflow_Cash",
        "Total_Financing_Outflow",
    ):
        field = next(
            item
            for item in negative_outflows.periods[0].fields
            if item.field_id == field_id
        )
        assert field.value is not None
        negative_outflows = replace_amount(
            negative_outflows,
            field_id,
            str(-abs(field.value)),
        )

    validated = fetch_validators.validate_cash_flow_statement(negative_outflows)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_cash_flow_missing_operand_is_skipped(
    balanced_cash_flow_result: FinancialStatementResult,
) -> None:
    missing = remove_amount(balanced_cash_flow_result, "Tax_Refund_Cash")

    validated = fetch_validators.validate_cash_flow_statement(missing)

    check = check_by_name(validated, "cash.total_operating_inflow")
    assert check.status == "skipped"
    assert check.difference is None
    assert check.missing_fields == ["Tax_Refund_Cash"]


def income_statement_fields() -> list[AmountField]:
    return [
        amount_field("Operating_Revenue", "200", section="income_statement"),
        amount_field(
            "Operating_Cost",
            "80",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Business_Tax_Surcharges",
            "20",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Main_Business_Profit",
            "100",
            section="income_statement",
            calculation_role="subtotal",
        ),
        amount_field(
            "Selling_Expenses",
            "10",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Administrative_Expenses",
            "20",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Financial_Expenses",
            "5",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Interest_Income",
            "999",
            section="income_statement",
            calculation_role="memo",
        ),
        amount_field(
            "Asset_Impairment_Loss",
            "5",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Fair_Value_Change_Income",
            "3",
            section="income_statement",
        ),
        amount_field("Investment_Income", "7", section="income_statement"),
        amount_field(
            "Operating_Profit",
            "70",
            section="income_statement",
            calculation_role="total",
        ),
        amount_field(
            "Non_Operating_Income",
            "10",
            section="income_statement",
        ),
        amount_field(
            "Non_Operating_Expense",
            "5",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Total_Profit",
            "75",
            section="income_statement",
            calculation_role="total",
        ),
        amount_field(
            "Income_Tax_Expense",
            "15",
            section="income_statement",
            sign=-1,
        ),
        amount_field(
            "Net_Profit",
            "60",
            section="income_statement",
            calculation_role="total",
        ),
    ]


@pytest.fixture
def balanced_income_result() -> FinancialStatementResult:
    return financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())


def test_income_statement_runs_four_checks(
    balanced_income_result: FinancialStatementResult,
) -> None:
    validated = fetch_validators.validate_income_statement(balanced_income_result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 4


@pytest.mark.parametrize(
    ("field_id", "broken_value", "check_name"),
    [
        ("Main_Business_Profit", "100.11", "income.main_business_profit"),
        ("Operating_Profit", "70.11", "income.operating_profit"),
        ("Total_Profit", "75.11", "income.total_profit"),
        ("Net_Profit", "60.11", "income.net_profit"),
    ],
)
def test_each_income_statement_formula_can_fail(
    balanced_income_result: FinancialStatementResult,
    field_id: str,
    broken_value: str,
    check_name: str,
) -> None:
    broken = replace_amount(balanced_income_result, field_id, broken_value)

    validated = fetch_validators.validate_income_statement(broken)

    assert check_by_name(validated, check_name).status == "failed"


def test_missing_operand_is_skipped_not_treated_as_zero(
    balanced_income_result: FinancialStatementResult,
) -> None:
    result = remove_amount(balanced_income_result, "Investment_Income")

    validated = fetch_validators.validate_income_statement(result)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    assert any(check.status == "skipped" for check in validated.validation.checks)
    check = check_by_name(validated, "income.operating_profit")
    assert check.missing_fields == ["Investment_Income"]
    assert check.expected is None
    assert check.difference is None


def test_income_expenses_accept_positive_amounts(
    balanced_income_result: FinancialStatementResult,
) -> None:
    validated = fetch_validators.validate_income_statement(balanced_income_result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_income_expenses_preserve_existing_negative_sign(
    balanced_income_result: FinancialStatementResult,
) -> None:
    negative_expenses = balanced_income_result
    for field_id in (
        "Operating_Cost",
        "Business_Tax_Surcharges",
        "Selling_Expenses",
        "Administrative_Expenses",
        "Financial_Expenses",
        "Asset_Impairment_Loss",
        "Non_Operating_Expense",
        "Income_Tax_Expense",
    ):
        field = next(
            item
            for item in negative_expenses.periods[0].fields
            if item.field_id == field_id
        )
        assert field.value is not None
        negative_expenses = replace_amount(
            negative_expenses,
            field_id,
            str(-abs(field.value)),
        )

    validated = fetch_validators.validate_income_statement(negative_expenses)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_income_wrong_cost_sign_cannot_pass_with_self_consistent_wrong_targets() -> None:
    result = financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())
    broken = replace_field_metadata(result, "Operating_Cost", sign=1)
    for field_id, value in (
        ("Main_Business_Profit", "260"),
        ("Operating_Profit", "230"),
        ("Total_Profit", "235"),
        ("Net_Profit", "220"),
    ):
        broken = replace_amount(broken, field_id, value)

    validated = fetch_validators.validate_income_statement(broken)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    check = check_by_name(validated, "income.main_business_profit")
    assert check.status == "skipped"
    assert check.missing_fields == ["Operating_Cost"]
    assert not all(item.status == "passed" for item in validated.validation.checks)


@pytest.mark.parametrize(
    ("field_id", "metadata", "check_name"),
    [
        (
            "Investment_Income",
            {"section": "other"},
            "income.operating_profit",
        ),
        (
            "Selling_Expenses",
            {"calculation_role": "memo"},
            "income.operating_profit",
        ),
    ],
)
def test_income_fixed_operand_with_wrong_metadata_is_skipped(
    field_id: str,
    metadata: dict[str, str],
    check_name: str,
) -> None:
    result = financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())
    broken = replace_field_metadata(
        result,
        field_id,
        section=metadata.get("section"),
        calculation_role=metadata.get("calculation_role"),
    )

    validated = fetch_validators.validate_income_statement(broken)

    check = check_by_name(validated, check_name)
    assert check.status == "skipped"
    assert field_id in check.missing_fields


@pytest.mark.parametrize(
    ("section", "calculation_role", "sign"),
    [
        ("other", None, None),
        (None, "total", None),
        (None, None, -1),
    ],
)
def test_income_fixed_target_with_wrong_contract_is_skipped(
    section: str | None,
    calculation_role: str | None,
    sign: int | None,
) -> None:
    result = financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())
    broken = replace_field_metadata(
        result,
        "Main_Business_Profit",
        section=section,
        calculation_role=calculation_role,
        sign=sign,
    )

    validated = fetch_validators.validate_income_statement(broken)

    check = check_by_name(validated, "income.main_business_profit")
    assert check.status == "skipped"
    assert check.missing_fields == ["Main_Business_Profit"]


def test_treasury_stock_wrong_sign_cannot_pass_a_self_consistent_balance() -> None:
    result = financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())
    period = result.periods[0]
    contract_asset = amount_field("Contract_Assets", "10", section="current_assets")
    broken = result.model_copy(
        update={
            "periods": [
                period.model_copy(update={"fields": [*period.fields, contract_asset]})
            ]
        }
    )
    broken = replace_field_metadata(broken, "Treasury_Stock", sign=1)
    for field_id, value in (
        ("Total_Current_Assets", "60"),
        ("Total_Assets", "110"),
        ("Total_Equity", "60"),
        ("Total_Liability_Equity", "110"),
    ):
        broken = replace_amount(broken, field_id, value)

    validated = validate_balance_sheet(broken)

    assert validated.validation is not None
    assert validated.validation.status == "partial"
    check = check_by_name(validated, "balance.total_equity")
    assert check.status == "skipped"
    assert check.missing_fields == ["Treasury_Stock"]


def test_balance_fixed_target_cannot_masquerade_as_new_component() -> None:
    result = financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())
    broken = replace_field_metadata(
        result,
        "Total_Assets",
        section="current_assets",
        calculation_role="component",
    )

    validated = validate_balance_sheet(broken)

    assert check_by_name(validated, "balance.total_current_assets").status == "passed"
    target_check = check_by_name(validated, "balance.total_assets_from_sections")
    assert target_check.status == "skipped"
    assert target_check.missing_fields == ["Total_Assets"]
    reconciliation = check_by_name(
        validated,
        "balance.assets_equal_liabilities_and_equity",
    )
    assert reconciliation.status == "skipped"
    assert reconciliation.missing_fields == ["Total_Assets"]


def test_cash_fixed_operand_with_wrong_contract_is_skipped() -> None:
    result = financial_result(MaterialType.CASH_FLOW_STATEMENT, cash_flow_fields())
    broken = replace_field_metadata(
        result,
        "Cash_Paid_For_Purchase",
        section="other",
        calculation_role="memo",
        sign=-1,
    )

    validated = fetch_validators.validate_cash_flow_statement(broken)

    check = check_by_name(validated, "cash.total_operating_outflow")
    assert check.status == "skipped"
    assert check.missing_fields == ["Cash_Paid_For_Purchase"]


def test_new_balance_component_keeps_dynamic_sign_semantics() -> None:
    result = financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())
    period = result.periods[0]
    reserve = amount_field(
        "Contract_Asset_Reserve",
        "10",
        section="current_assets",
        sign=-1,
    )
    adjusted = result.model_copy(
        update={
            "periods": [period.model_copy(update={"fields": [*period.fields, reserve]})]
        }
    )
    for field_id, value in (
        ("Total_Current_Assets", "40"),
        ("Total_Assets", "90"),
        ("Undistributed_Profit", "5"),
        ("Total_Equity", "40"),
        ("Total_Liability_Equity", "90"),
    ):
        adjusted = replace_amount(adjusted, field_id, value)

    validated = validate_balance_sheet(adjusted)

    assert validated.validation is not None
    assert validated.validation.status == "passed"


def test_balance_sheet_two_periods_have_unique_locatable_check_names() -> None:
    result = financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())
    two_periods = duplicate_period(result)
    broken_second_period = replace_amount_in_period(
        two_periods,
        1,
        "Total_Assets",
        "100.11",
    )

    validated = validate_balance_sheet(broken_second_period)

    assert validated.validation is not None
    checks = validated.validation.checks
    names = [check.name for check in checks]
    assert len(checks) == 16
    assert len(names) == len(set(names))
    by_name = {check.name: check for check in checks}
    assert (
        by_name["period[0]:2024:balance.total_assets_from_sections"].status
        == "passed"
    )
    assert (
        by_name["period[1]:2024:balance.total_assets_from_sections"].status
        == "failed"
    )


def test_cash_flow_two_periods_have_unique_locatable_check_names() -> None:
    result = financial_result(MaterialType.CASH_FLOW_STATEMENT, cash_flow_fields())
    two_periods = duplicate_period(result)
    broken_second_period = replace_amount_in_period(
        two_periods,
        1,
        "Total_Operating_Inflow",
        "130.11",
    )

    validated = fetch_validators.validate_cash_flow_statement(broken_second_period)

    assert validated.validation is not None
    checks = validated.validation.checks
    names = [check.name for check in checks]
    assert len(checks) == 20
    assert len(names) == len(set(names))
    by_name = {check.name: check for check in checks}
    assert by_name["period[0]:2024:cash.total_operating_inflow"].status == "passed"
    assert by_name["period[1]:2024:cash.total_operating_inflow"].status == "failed"


def test_income_statement_two_periods_have_unique_locatable_check_names() -> None:
    result = financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())
    two_periods = duplicate_period(result)
    broken_second_period = replace_amount_in_period(
        two_periods,
        1,
        "Main_Business_Profit",
        "100.11",
    )

    validated = fetch_validators.validate_income_statement(broken_second_period)

    assert validated.validation is not None
    checks = validated.validation.checks
    names = [check.name for check in checks]
    assert len(checks) == 8
    assert len(names) == len(set(names))
    by_name = {check.name: check for check in checks}
    assert by_name["period[0]:2024:income.main_business_profit"].status == "passed"
    assert by_name["period[1]:2024:income.main_business_profit"].status == "failed"


def source_field(name: str, value: str | None) -> SourceField:
    return SourceField(name=name, value=value, confidence=99)


def account_statement_result() -> AccountStatementResult:
    columns = ["交易日期", "收入金额", "支出金额", "余额"]
    return AccountStatementResult(
        result_kind="account_statement",
        document_type=MaterialType.BANK_STATEMENT,
        metadata=[source_field("户名", "示例企业")],
        columns=columns,
        transactions=[
            TransactionRow(
                row_index=1,
                cells=[
                    source_field("交易日期", "2024-01-01"),
                    source_field("收入金额", "100.00"),
                    source_field("支出金额", None),
                    source_field("余额", "100.00"),
                ],
            ),
            TransactionRow(
                row_index=2,
                cells=[
                    source_field("交易日期", "2024-01-02"),
                    source_field("收入金额", None),
                    source_field("支出金额", "30.00"),
                    source_field("余额", "70.00"),
                ],
            ),
        ],
        confidence_score=99,
        error_message="保留流水提取提示",
    )


def account_check_by_name(result: AccountStatementResult, name: str) -> ValidationCheck:
    assert result.validation is not None
    return next(check for check in result.validation.checks if check.name == name)


def test_account_statement_validates_structure_without_computing_values() -> None:
    result = account_statement_result()
    original_transactions = result.transactions
    original_dump = result.model_dump()

    validated = fetch_validators.validate_account_statement(result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert validated.status == "success"
    assert validated.transactions == original_transactions
    assert result.model_dump() == original_dump
    assert validated.error_message == result.error_message
    assert {
        "income",
        "expense",
        "balance",
        "totals",
        "income_total",
        "expense_total",
        "balance_total",
    }.isdisjoint(validated.model_dump())


def test_account_statement_rejects_duplicate_columns() -> None:
    result = account_statement_result().model_copy(
        update={"columns": ["交易日期", "收入金额", "收入金额", "余额"]}
    )

    validated = fetch_validators.validate_account_statement(result)

    assert validated.status == "validation_warning"
    assert account_check_by_name(validated, "account.columns_unique").status == "failed"


def test_account_statement_rejects_duplicate_row_indexes() -> None:
    result = account_statement_result()
    duplicate = result.transactions[1].model_copy(update={"row_index": 1})
    broken = result.model_copy(update={"transactions": [result.transactions[0], duplicate]})

    validated = fetch_validators.validate_account_statement(broken)

    assert account_check_by_name(validated, "account.row_indexes_unique").status == "failed"


def test_account_statement_rejects_unknown_cell_names() -> None:
    result = account_statement_result()
    first_row = result.transactions[0]
    unknown_cell = first_row.cells[0].model_copy(update={"name": "未知列"})
    broken_row = first_row.model_copy(update={"cells": [unknown_cell, *first_row.cells[1:]]})
    broken = result.model_copy(
        update={"transactions": [broken_row, *result.transactions[1:]]}
    )

    validated = fetch_validators.validate_account_statement(broken)

    assert account_check_by_name(validated, "account.cell_names_known").status == "failed"


def test_account_statement_rejects_duplicate_cell_names() -> None:
    result = account_statement_result()
    first_row = result.transactions[0]
    duplicate = first_row.cells[1].model_copy(update={"name": "交易日期"})
    broken_row = first_row.model_copy(
        update={"cells": [first_row.cells[0], duplicate, *first_row.cells[2:]]}
    )
    broken = result.model_copy(
        update={"transactions": [broken_row, *result.transactions[1:]]}
    )

    validated = fetch_validators.validate_account_statement(broken)

    assert account_check_by_name(validated, "account.cell_names_unique").status == "failed"


def test_account_statement_requires_complete_ordered_column_coverage() -> None:
    result = account_statement_result()
    first_row = result.transactions[0]
    missing_cell_row = first_row.model_copy(update={"cells": first_row.cells[:-1]})
    missing_cell_result = result.model_copy(
        update={"transactions": [missing_cell_row, *result.transactions[1:]]}
    )

    missing_validated = fetch_validators.validate_account_statement(
        missing_cell_result
    )

    assert (
        account_check_by_name(missing_validated, "account.columns_fully_covered").status
        == "failed"
    )

    reordered_row = first_row.model_copy(
        update={"cells": [first_row.cells[1], first_row.cells[0], *first_row.cells[2:]]}
    )
    reordered_result = result.model_copy(
        update={"transactions": [reordered_row, *result.transactions[1:]]}
    )

    reordered_validated = fetch_validators.validate_account_statement(
        reordered_result
    )

    assert (
        account_check_by_name(
            reordered_validated,
            "account.columns_fully_covered",
        ).status
        == "failed"
    )


def test_account_statement_missing_cell_value_is_preserved_and_valid() -> None:
    result = account_statement_result()

    validated = fetch_validators.validate_account_statement(result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert validated.transactions[0].cells[2].value is None


def other_material_result() -> OtherMaterialResult:
    return OtherMaterialResult(
        result_kind="other_material",
        tags=[OtherTag.SUBJECT_AND_EQUITY, OtherTag.FINANCIAL_INFORMATION],
        summary=" 企业综合材料摘要 ",
        sections=[
            ExtractedSection(
                title="企业概况",
                content="原始章节内容",
                confidence=95,
                page_indexes=[0, 2],
            )
        ],
        error_message="保留 other 提取提示",
    )


def other_check_by_name(result: OtherMaterialResult, name: str) -> ValidationCheck:
    assert result.validation is not None
    return next(check for check in result.validation.checks if check.name == name)


def test_other_material_passes_without_rewriting_content() -> None:
    result = other_material_result()
    original_dump = result.model_dump()

    validated = fetch_validators.validate_other_material(result, list(result.tags))

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert validated.status == "success"
    assert validated.tags == result.tags
    assert validated.summary == result.summary
    assert validated.sections == result.sections
    assert validated.error_message == result.error_message
    assert result.model_dump() == original_dump


def test_other_material_requires_exact_run_one_tag_order() -> None:
    result = other_material_result()
    expected_tags = [OtherTag.FINANCIAL_INFORMATION, OtherTag.SUBJECT_AND_EQUITY]

    validated = fetch_validators.validate_other_material(result, expected_tags)

    assert validated.status == "validation_warning"
    assert other_check_by_name(validated, "other.tags_match_run_one").status == "failed"
    assert validated.tags == result.tags


def test_other_material_rejects_blank_summary_without_rewriting_it() -> None:
    result = other_material_result().model_copy(update={"summary": " \n\t "})

    validated = fetch_validators.validate_other_material(result, list(result.tags))

    assert other_check_by_name(validated, "other.summary_nonempty").status == "failed"
    assert validated.summary == " \n\t "


def test_other_material_rejects_negative_page_indexes_without_rewriting_sections() -> None:
    result = other_material_result()
    section = result.sections[0].model_copy(update={"page_indexes": [0, -1]})
    broken = result.model_copy(update={"sections": [section]})

    validated = fetch_validators.validate_other_material(broken, list(broken.tags))

    assert other_check_by_name(validated, "other.page_indexes_nonnegative").status == "failed"
    assert validated.sections == broken.sections


def test_all_validators_only_change_status_and_validation() -> None:
    balance = financial_result(MaterialType.BALANCE_SHEET, balance_sheet_fields())
    balance_before = balance.model_dump()
    validated_balance = validate_balance_sheet(balance)
    assert balance.model_dump() == balance_before
    assert validated_balance.model_dump(exclude={"status", "validation"}) == (
        balance.model_dump(exclude={"status", "validation"})
    )

    cash_flow = financial_result(MaterialType.CASH_FLOW_STATEMENT, cash_flow_fields())
    cash_flow_before = cash_flow.model_dump()
    validated_cash_flow = fetch_validators.validate_cash_flow_statement(cash_flow)
    assert cash_flow.model_dump() == cash_flow_before
    assert validated_cash_flow.model_dump(exclude={"status", "validation"}) == (
        cash_flow.model_dump(exclude={"status", "validation"})
    )

    income = financial_result(MaterialType.INCOME_STATEMENT, income_statement_fields())
    income_before = income.model_dump()
    validated_income = fetch_validators.validate_income_statement(income)
    assert income.model_dump() == income_before
    assert validated_income.model_dump(exclude={"status", "validation"}) == (
        income.model_dump(exclude={"status", "validation"})
    )

    account = account_statement_result()
    account_before = account.model_dump()
    validated_account = fetch_validators.validate_account_statement(account)
    assert account.model_dump() == account_before
    assert validated_account.model_dump(exclude={"status", "validation"}) == (
        account.model_dump(exclude={"status", "validation"})
    )

    other = other_material_result()
    other_before = other.model_dump()
    validated_other = fetch_validators.validate_other_material(other, list(other.tags))
    assert other.model_dump() == other_before
    assert validated_other.model_dump(exclude={"status", "validation"}) == (
        other.model_dump(exclude={"status", "validation"})
    )
