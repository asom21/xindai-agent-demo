from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ThinkingLevel(StrEnum):
    OFF = "off"
    LOW = "low"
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


class FetchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    message: str = Field(min_length=1)
    document_text: str | None = None
    thinking_level: ThinkingLevel = ThinkingLevel.LOW

    @field_validator("message")
    @classmethod
    def reject_blank_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value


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


class DirectAnswerReason(StrEnum):
    CHAT = "chat"
    MISSING_DOCUMENT = "missing_document"
    OUT_OF_SCOPE = "out_of_scope"
    UNSUPPORTED_MATERIAL = "unsupported_material"


class DirectAnswerResult(BaseModel):
    result_type: Literal["direct_answer"] = "direct_answer"
    reason: DirectAnswerReason
    answer: str = Field(min_length=1)
    detected_document_type: MaterialType | None = None


class ModelDirectAnswerResult(BaseModel):
    result_type: Literal["direct_answer"] = "direct_answer"
    reason: Literal[
        DirectAnswerReason.CHAT,
        DirectAnswerReason.MISSING_DOCUMENT,
        DirectAnswerReason.OUT_OF_SCOPE,
    ]
    answer: str = Field(min_length=1)
    detected_document_type: MaterialType | None = None


class RouteDecision(BaseModel):
    decision: Literal["route"] = "route"
    intent: IntentResult


class RespondDecision(BaseModel):
    decision: Literal["respond"] = "respond"
    response: ModelDirectAnswerResult


FetchDecision = Annotated[
    RouteDecision | RespondDecision,
    Field(discriminator="decision"),
]

ResultFormat = Literal["json", "markdown", "text"]
FetchBusinessResult = dict[str, Any] | str
FetchResult = DirectAnswerResult | FetchBusinessResult
