from collections.abc import Mapping, Sequence
from decimal import Decimal
from enum import StrEnum
from math import isfinite
from typing import Annotated, Literal, Self, cast
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    PositiveInt,
    RootModel,
    field_validator,
    model_validator,
)


class ThinkingLevel(StrEnum):
    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MaterialType(StrEnum):
    VALUE_ADDED_INVOICE = "Valueadded_invoice"
    COMMON_INVOICE = "Common_invoice"
    QUOTA_INVOICE = "Quota_invoice"
    TAXI_INVOICE = "Taxi_invoice"
    TRAIN_TICKET = "Train_ticket"
    ID_CARD = "ID_Card"
    BUSINESS_LICENSE = "Business_License"
    BALANCE_SHEET = "Balance_Sheet"
    CASH_FLOW_STATEMENT = "Cash_Flow_Statement"
    INCOME_STATEMENT = "Income_Statement"
    BANK_STATEMENT = "Bank_Statement"
    ALIPAY_STATEMENT = "Alipay_Statement"
    WECHAT_PAY_STATEMENT = "WeChatPay_Statement"
    OTHER = "other"


class OtherTag(StrEnum):
    SUBJECT_AND_EQUITY = "主体与股权信息"
    GOVERNANCE_AND_PERSONNEL = "治理与人员信息"
    OPERATIONS_AND_PRODUCTS = "经营与产品信息"
    COOPERATION_AND_CREDIT = "合作与资信信息"
    FINANCIAL_INFORMATION = "财务信息"


DocumentPayload = dict[str, JsonValue] | list[JsonValue]


def _reject_non_finite_json_numbers(value: object) -> object:
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return value
    if isinstance(value, Mapping):
        mapping = cast(Mapping[object, object], value)
        for nested_value in mapping.values():
            _reject_non_finite_json_numbers(nested_value)
        return mapping
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        sequence = cast(Sequence[object], value)
        for nested_value in sequence:
            _reject_non_finite_json_numbers(nested_value)
        return sequence
    return value


class FetchRunRequest(BaseModel):
    conversation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=4_000)
    document_payload: DocumentPayload
    thinking_level: ThinkingLevel = ThinkingLevel.MEDIUM

    @field_validator("document_payload", mode="before")
    @classmethod
    def validate_finite_document_payload(cls, value: object) -> object:
        return _reject_non_finite_json_numbers(value)


class IntentResult(BaseModel):
    document_type: MaterialType
    tags: list[OtherTag] = Field(default_factory=list[OtherTag])
    confidence: float = Field(ge=0, le=1)
    reason_summary: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def validate_tags_only_for_other(self) -> Self:
        if self.document_type != MaterialType.OTHER and self.tags:
            raise ValueError("tags must be empty unless document_type is other")
        return self


class BoundingBox(RootModel[tuple[float, float, float, float]]):
    model_config = ConfigDict(allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        x1, y1, x2, y2 = self.root
        if x2 < x1 or y2 < y1:
            raise ValueError("bbox coordinates must be ordered")
        return self


class SourceField(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    value: str | None = None
    confidence: int = Field(ge=0, le=100)
    bbox: BoundingBox | None = None


class AmountField(BaseModel):
    field_id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    label: str = Field(min_length=1, max_length=200)
    row_no: str = Field(pattern=r"^(|[0-9]{4,})$")
    section: Literal[
        "current_assets",
        "noncurrent_assets",
        "current_liabilities",
        "noncurrent_liabilities",
        "equity",
        "balance_sheet_reconciliation",
        "operating_cash_flow",
        "investing_cash_flow",
        "financing_cash_flow",
        "cash_reconciliation",
        "income_statement",
        "other",
    ]
    calculation_role: Literal["header", "component", "subtotal", "total", "memo"]
    sign: Literal[-1, 1] = 1
    value: Decimal | None = None
    confidence: int = Field(ge=0, le=100)
    bbox: BoundingBox | None = None


class StatementPeriod(BaseModel):
    report_year: str = Field(pattern=r"^[0-9]{4}$")
    report_date: str | None = None
    fields: list[AmountField]

    @model_validator(mode="after")
    def validate_unique_field_ids(self) -> Self:
        field_ids = [field.field_id for field in self.fields]
        if len(field_ids) != len(set(field_ids)):
            raise ValueError("duplicate field_id values are not allowed")
        return self


class ValidationCheck(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    status: Literal["passed", "failed", "skipped"]
    expected: Decimal | None = None
    actual: Decimal | None = None
    difference: Decimal | None = None
    missing_fields: list[str] = Field(default_factory=list[str])


class ValidationSummary(BaseModel):
    status: Literal["passed", "failed", "partial"]
    checks: list[ValidationCheck]
    missing_fields: list[str] = Field(default_factory=list[str])


class FinancialStatementResult(BaseModel):
    result_kind: Literal["financial_statement"]
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[
        MaterialType.BALANCE_SHEET,
        MaterialType.CASH_FLOW_STATEMENT,
        MaterialType.INCOME_STATEMENT,
    ]
    report_info: list[SourceField]
    periods: list[StatementPeriod] = Field(min_length=1)
    confidence_score: int = Field(ge=0, le=100)
    validation: ValidationSummary | None = None
    error_message: str | None = None


class TransactionRow(BaseModel):
    row_index: PositiveInt
    cells: list[SourceField] = Field(min_length=1)


class AccountStatementResult(BaseModel):
    result_kind: Literal["account_statement"]
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[
        MaterialType.BANK_STATEMENT,
        MaterialType.ALIPAY_STATEMENT,
        MaterialType.WECHAT_PAY_STATEMENT,
    ]
    metadata: list[SourceField]
    columns: list[str] = Field(min_length=1)
    transactions: list[TransactionRow]
    confidence_score: int = Field(ge=0, le=100)
    validation: ValidationSummary | None = None
    error_message: str | None = None


class ExtractedSection(BaseModel):
    title: str
    content: str
    confidence: int = Field(ge=0, le=100)
    page_indexes: list[int] = Field(default_factory=list[int])


class OtherMaterialResult(BaseModel):
    result_kind: Literal["other_material"]
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[MaterialType.OTHER] = MaterialType.OTHER
    tags: list[OtherTag]
    summary: str
    sections: list[ExtractedSection]
    validation: ValidationSummary | None = None
    error_message: str | None = None


FetchBusinessResult = Annotated[
    FinancialStatementResult | AccountStatementResult | OtherMaterialResult,
    Field(discriminator="result_kind"),
]
