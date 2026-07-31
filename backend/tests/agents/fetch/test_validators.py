from decimal import Decimal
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
    return [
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


def remove_amount(
    result: FinancialStatementResult,
    field_id: str,
) -> FinancialStatementResult:
    return replace_amount(result, field_id, None)


def values_by_period(result: FinancialStatementResult) -> list[list[Decimal | None]]:
    return [[field.value for field in period.fields] for period in result.periods]


def check_by_name(result: FinancialStatementResult, name: str) -> ValidationCheck:
    assert result.validation is not None
    return next(check for check in result.validation.checks if check.name == name)


def test_balance_sheet_runs_eight_checks(
    balanced_balance_sheet_result: FinancialStatementResult,
) -> None:
    validated = validate_balance_sheet(balanced_balance_sheet_result)

    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 8
    assert validated.status == "success"
    assert validated.error_message == balanced_balance_sheet_result.error_message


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
