from collections.abc import Callable, Iterable
from decimal import Decimal

from app.agents.fetch.models import (
    AccountStatementResult,
    AmountField,
    FinancialStatementResult,
    OtherMaterialResult,
    OtherTag,
    StatementPeriod,
    ValidationCheck,
    ValidationSummary,
)

TOLERANCE = Decimal("0.10")

FieldIndex = dict[str, AmountField]


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _signed_amount(field: AmountField) -> Decimal | None:
    value = field.value
    if value is None:
        return None
    if field.sign == -1 and value > 0:
        return -value
    return value


def _field_index(period: StatementPeriod) -> FieldIndex:
    return {field.field_id: field for field in period.fields}


def _missing(index: FieldIndex, field_ids: Iterable[str]) -> list[str]:
    return [
        field_id
        for field_id in field_ids
        if field_id not in index or index[field_id].value is None
    ]


def _sum_decimals(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0))


def _calculation_check(
    *,
    name: str,
    index: FieldIndex,
    target_id: str,
    operand_ids: list[str],
    calculate_expected: Callable[[list[Decimal]], Decimal] = _sum_decimals,
    normalize_actual: Callable[[Decimal], Decimal] | None = None,
) -> ValidationCheck:
    missing_operands = _missing(index, operand_ids)
    target = index.get(target_id)
    actual = None if target is None else target.value
    if actual is not None and normalize_actual is not None:
        actual = normalize_actual(actual)

    expected: Decimal | None = None
    if not missing_operands:
        operand_values = [index[field_id].value for field_id in operand_ids]
        if all(value is not None for value in operand_values):
            expected = calculate_expected(
                [value for value in operand_values if value is not None]
            )

    missing_fields = _unique([*_missing(index, [target_id]), *missing_operands])
    if missing_fields:
        return ValidationCheck(
            name=name,
            status="skipped",
            expected=expected,
            actual=actual,
            difference=None,
            missing_fields=missing_fields,
        )

    if expected is None or actual is None:
        raise AssertionError("complete calculation unexpectedly lacks values")
    difference = abs(actual - expected)
    return ValidationCheck(
        name=name,
        status="passed" if difference <= TOLERANCE else "failed",
        expected=expected,
        actual=actual,
        difference=difference,
    )


def _section_component_check(
    *,
    name: str,
    index: FieldIndex,
    target_id: str,
    section: str,
    excluded_ids: set[str] | None = None,
) -> ValidationCheck:
    excluded = excluded_ids or set()
    operands = [
        field
        for field in index.values()
        if field.section == section
        and field.calculation_role == "component"
        and field.field_id not in excluded
    ]
    operand_ids = [field.field_id for field in operands]

    return _calculation_check(
        name=name,
        index=index,
        target_id=target_id,
        operand_ids=operand_ids,
        calculate_expected=lambda _: sum(
            (
                signed
                for field in operands
                if (signed := _signed_amount(field)) is not None
            ),
            Decimal(0),
        ),
    )


def apply_validation[
    ResultT: (FinancialStatementResult, AccountStatementResult, OtherMaterialResult)
](result: ResultT, checks: list[ValidationCheck]) -> ResultT:
    has_failed = any(check.status == "failed" for check in checks)
    has_skipped = any(check.status == "skipped" for check in checks)
    if has_failed:
        summary_status = "failed"
    elif has_skipped:
        summary_status = "partial"
    else:
        summary_status = "passed"

    summary = ValidationSummary(
        status=summary_status,
        checks=checks,
        missing_fields=_unique(
            field_id for check in checks for field_id in check.missing_fields
        ),
    )
    business_status = "success" if summary_status == "passed" else "validation_warning"
    return result.model_copy(
        update={"validation": summary, "status": business_status}
    )


def _balance_sheet_period_checks(period: StatementPeriod) -> list[ValidationCheck]:
    index = _field_index(period)

    inventory_exclusions = {"Inventory", "Inventory_Depreciation_Reserve"}
    if index.get("Net_Inventory") is None or index["Net_Inventory"].value is None:
        inventory_exclusions = {"Net_Inventory"}

    fixed_asset_exclusions = {"Original_Fixed_Assets", "Accumulated_Depreciation"}
    if index.get("Net_Fixed_Assets") is None or index["Net_Fixed_Assets"].value is None:
        fixed_asset_exclusions = {"Net_Fixed_Assets"}

    checks = [
        _section_component_check(
            name="balance.total_current_assets",
            index=index,
            target_id="Total_Current_Assets",
            section="current_assets",
            excluded_ids=inventory_exclusions,
        ),
        _section_component_check(
            name="balance.total_noncurrent_assets",
            index=index,
            target_id="Total_Noncurrent_Assets",
            section="noncurrent_assets",
            excluded_ids=fixed_asset_exclusions,
        ),
        _calculation_check(
            name="balance.total_assets_from_sections",
            index=index,
            target_id="Total_Assets",
            operand_ids=["Total_Current_Assets", "Total_Noncurrent_Assets"],
        ),
        _section_component_check(
            name="balance.total_current_liabilities",
            index=index,
            target_id="Total_Current_Liabilities",
            section="current_liabilities",
        ),
        _section_component_check(
            name="balance.total_noncurrent_liabilities",
            index=index,
            target_id="Total_Noncurrent_Liabilities",
            section="noncurrent_liabilities",
        ),
        _calculation_check(
            name="balance.total_liabilities",
            index=index,
            target_id="Total_Liabilities",
            operand_ids=[
                "Total_Current_Liabilities",
                "Total_Noncurrent_Liabilities",
            ],
        ),
        _section_component_check(
            name="balance.total_equity",
            index=index,
            target_id="Total_Equity",
            section="equity",
        ),
        _balance_reconciliation_check(index),
    ]
    return checks


def _balance_reconciliation_check(index: FieldIndex) -> ValidationCheck:
    name = "balance.assets_equal_liabilities_and_equity"
    target_id = "Total_Assets"
    operand_ids = ["Total_Liabilities", "Total_Equity"]
    missing_operands = _missing(index, operand_ids)
    target = index.get(target_id)
    actual = None if target is None else target.value
    expected = None
    if not missing_operands:
        liabilities = index["Total_Liabilities"].value
        equity = index["Total_Equity"].value
        if liabilities is not None and equity is not None:
            expected = liabilities + equity

    missing_fields = _unique([*_missing(index, [target_id]), *missing_operands])
    if missing_fields:
        return ValidationCheck(
            name=name,
            status="skipped",
            expected=expected,
            actual=actual,
            difference=None,
            missing_fields=missing_fields,
        )

    if expected is None or actual is None:
        raise AssertionError("complete balance reconciliation unexpectedly lacks values")
    differences = [abs(actual - expected)]
    right_side_total = index.get("Total_Liability_Equity")
    if right_side_total is not None and right_side_total.value is not None:
        differences.append(abs(right_side_total.value - expected))
    difference = max(differences)
    return ValidationCheck(
        name=name,
        status="passed" if difference <= TOLERANCE else "failed",
        expected=expected,
        actual=actual,
        difference=difference,
    )


def validate_balance_sheet(
    result: FinancialStatementResult,
) -> FinancialStatementResult:
    checks = [
        check
        for period in result.periods
        for check in _balance_sheet_period_checks(period)
    ]
    return apply_validation(result, checks)


def _cash_outflow_subtotal_check(
    *,
    name: str,
    index: FieldIndex,
    target_id: str,
    operand_ids: list[str],
) -> ValidationCheck:
    return _calculation_check(
        name=name,
        index=index,
        target_id=target_id,
        operand_ids=operand_ids,
        calculate_expected=lambda values: sum(
            (abs(value) for value in values),
            Decimal(0),
        ),
        normalize_actual=abs,
    )


def _cash_net_check(
    *,
    name: str,
    index: FieldIndex,
    target_id: str,
    inflow_id: str,
    outflow_id: str,
) -> ValidationCheck:
    return _calculation_check(
        name=name,
        index=index,
        target_id=target_id,
        operand_ids=[inflow_id, outflow_id],
        calculate_expected=lambda values: values[0] - abs(values[1]),
    )


def _cash_flow_period_checks(period: StatementPeriod) -> list[ValidationCheck]:
    index = _field_index(period)
    return [
        _calculation_check(
            name="cash.total_operating_inflow",
            index=index,
            target_id="Total_Operating_Inflow",
            operand_ids=[
                "Cash_From_Sales_Goods",
                "Tax_Refund_Cash",
                "Other_Operating_Inflow_Cash",
            ],
        ),
        _cash_outflow_subtotal_check(
            name="cash.total_operating_outflow",
            index=index,
            target_id="Total_Operating_Outflow",
            operand_ids=[
                "Cash_Paid_For_Purchase",
                "Cash_Paid_For_Employees",
                "Taxes_Paid_Cash",
                "Other_Operating_Outflow_Cash",
            ],
        ),
        _cash_net_check(
            name="cash.net_operating_cash_flow",
            index=index,
            target_id="Net_Operating_Cash_Flow",
            inflow_id="Total_Operating_Inflow",
            outflow_id="Total_Operating_Outflow",
        ),
        _calculation_check(
            name="cash.total_investment_inflow",
            index=index,
            target_id="Total_Investment_Inflow",
            operand_ids=[
                "Cash_From_Investment_Recovery",
                "Cash_From_Investment_Income",
                "Cash_From_Noncurrent_Asset_Disposal",
                "Cash_From_Subsidiary_Disposal",
                "Other_Investment_Inflow_Cash",
            ],
        ),
        _cash_outflow_subtotal_check(
            name="cash.total_investment_outflow",
            index=index,
            target_id="Total_Investment_Outflow",
            operand_ids=[
                "Cash_Paid_For_Noncurrent_Asset",
                "Cash_Paid_For_Investment",
                "Cash_Paid_For_Subsidiary_Acquisition",
                "Other_Investment_Outflow_Cash",
            ],
        ),
        _cash_net_check(
            name="cash.net_investment_cash_flow",
            index=index,
            target_id="Net_Investment_Cash_Flow",
            inflow_id="Total_Investment_Inflow",
            outflow_id="Total_Investment_Outflow",
        ),
        _calculation_check(
            name="cash.total_financing_inflow",
            index=index,
            target_id="Total_Financing_Inflow",
            operand_ids=[
                "Cash_From_Capital_Injection",
                "Cash_From_Loan_Borrowing",
                "Other_Financing_Inflow_Cash",
            ],
        ),
        _cash_outflow_subtotal_check(
            name="cash.total_financing_outflow",
            index=index,
            target_id="Total_Financing_Outflow",
            operand_ids=[
                "Cash_Paid_For_Debt_Repayment",
                "Cash_Paid_For_Dividend_Interest",
                "Other_Financing_Outflow_Cash",
            ],
        ),
        _cash_net_check(
            name="cash.net_financing_cash_flow",
            index=index,
            target_id="Net_Financing_Cash_Flow",
            inflow_id="Total_Financing_Inflow",
            outflow_id="Total_Financing_Outflow",
        ),
        _calculation_check(
            name="cash.net_increase_cash_equivalent",
            index=index,
            target_id="Net_Increase_Cash_Equivalent",
            operand_ids=[
                "Net_Operating_Cash_Flow",
                "Net_Investment_Cash_Flow",
                "Net_Financing_Cash_Flow",
                "Exchange_Rate_Effect",
            ],
        ),
    ]


def validate_cash_flow_statement(
    result: FinancialStatementResult,
) -> FinancialStatementResult:
    checks = [
        check for period in result.periods for check in _cash_flow_period_checks(period)
    ]
    return apply_validation(result, checks)


def _sum_signed_amounts(index: FieldIndex, field_ids: list[str]) -> Decimal:
    values = [_signed_amount(index[field_id]) for field_id in field_ids]
    if any(value is None for value in values):
        raise AssertionError("complete signed calculation unexpectedly lacks values")
    return sum((value for value in values if value is not None), Decimal(0))


def _signed_formula_check(
    *,
    name: str,
    index: FieldIndex,
    target_id: str,
    operand_ids: list[str],
) -> ValidationCheck:
    return _calculation_check(
        name=name,
        index=index,
        target_id=target_id,
        operand_ids=operand_ids,
        calculate_expected=lambda _: _sum_signed_amounts(index, operand_ids),
    )


def _income_statement_period_checks(period: StatementPeriod) -> list[ValidationCheck]:
    index = _field_index(period)
    return [
        _signed_formula_check(
            name="income.main_business_profit",
            index=index,
            target_id="Main_Business_Profit",
            operand_ids=[
                "Operating_Revenue",
                "Operating_Cost",
                "Business_Tax_Surcharges",
            ],
        ),
        _signed_formula_check(
            name="income.operating_profit",
            index=index,
            target_id="Operating_Profit",
            operand_ids=[
                "Main_Business_Profit",
                "Selling_Expenses",
                "Administrative_Expenses",
                "Financial_Expenses",
                "Asset_Impairment_Loss",
                "Fair_Value_Change_Income",
                "Investment_Income",
            ],
        ),
        _signed_formula_check(
            name="income.total_profit",
            index=index,
            target_id="Total_Profit",
            operand_ids=[
                "Operating_Profit",
                "Non_Operating_Income",
                "Non_Operating_Expense",
            ],
        ),
        _signed_formula_check(
            name="income.net_profit",
            index=index,
            target_id="Net_Profit",
            operand_ids=["Total_Profit", "Income_Tax_Expense"],
        ),
    ]


def validate_income_statement(
    result: FinancialStatementResult,
) -> FinancialStatementResult:
    checks = [
        check
        for period in result.periods
        for check in _income_statement_period_checks(period)
    ]
    return apply_validation(result, checks)


def _structural_check(
    name: str,
    condition: bool,
    *,
    missing_fields: list[str] | None = None,
) -> ValidationCheck:
    return ValidationCheck(
        name=name,
        status="passed" if condition else "failed",
        missing_fields=missing_fields or [],
    )


def validate_account_statement(
    result: AccountStatementResult,
) -> AccountStatementResult:
    columns = result.columns
    column_set = set(columns)
    row_indexes = [row.row_index for row in result.transactions]
    row_cell_names = [
        [cell.name for cell in row.cells] for row in result.transactions
    ]
    missing_columns = _unique(
        column
        for names in row_cell_names
        for column in columns
        if column not in names
    )

    checks = [
        _structural_check(
            "account.columns_unique",
            bool(columns) and len(columns) == len(column_set),
        ),
        _structural_check(
            "account.row_indexes_unique",
            len(row_indexes) == len(set(row_indexes)),
        ),
        _structural_check(
            "account.cell_names_known",
            all(name in column_set for names in row_cell_names for name in names),
        ),
        _structural_check(
            "account.cell_names_unique",
            all(len(names) == len(set(names)) for names in row_cell_names),
        ),
        _structural_check(
            "account.columns_fully_covered",
            all(names == columns for names in row_cell_names),
            missing_fields=missing_columns,
        ),
    ]
    return apply_validation(result, checks)


def validate_other_material(
    result: OtherMaterialResult,
    expected_tags: list[OtherTag],
) -> OtherMaterialResult:
    checks = [
        _structural_check(
            "other.tags_match_run_one",
            result.tags == expected_tags,
        ),
        _structural_check(
            "other.summary_nonempty",
            bool(result.summary.strip()),
            missing_fields=[] if result.summary.strip() else ["summary"],
        ),
        _structural_check(
            "other.page_indexes_nonnegative",
            all(
                page_index >= 0
                for section in result.sections
                for page_index in section.page_indexes
            ),
        ),
    ]
    return apply_validation(result, checks)
