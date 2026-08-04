import json
from enum import StrEnum
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class ThinkingLevel(StrEnum):
    OFF = "off"
    LOW = "low"
    HIGH = "high"


class FetchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    message: str = Field(min_length=1)
    thinking_level: ThinkingLevel = ThinkingLevel.LOW

    @field_validator("message")
    @classmethod
    def reject_blank_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value


class IntentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    tag: str


class RouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["route"] = "route"
    intent: IntentResult


FetchDecision = RouteDecision


type IntentOutputErrorCode = Literal[
    "intent_output_empty",
    "intent_output_invalid_json",
    "intent_output_contract_mismatch",
    "intent_output_truncated",
]


class IntentOutputValidationError(ValueError):
    code: IntentOutputErrorCode

    def __init__(self, code: IntentOutputErrorCode, message: str) -> None:
        self.code = code
        super().__init__(message)


def parse_intent_output(raw_output: str) -> RouteDecision:
    if not raw_output.strip():
        raise IntentOutputValidationError(
            "intent_output_empty",
            "intent output must not be empty",
        )
    try:
        payload: object = json.loads(raw_output)
    except json.JSONDecodeError as error:
        raise IntentOutputValidationError(
            "intent_output_invalid_json",
            "intent output must be one bare JSON object",
        ) from error
    if not isinstance(payload, dict):
        raise IntentOutputValidationError(
            "intent_output_contract_mismatch",
            "intent output must contain only document_type and tag",
        )
    typed_payload = cast(dict[str, object], payload)
    if set(typed_payload) != {"document_type", "tag"}:
        raise IntentOutputValidationError(
            "intent_output_contract_mismatch",
            "intent output must contain only document_type and tag",
        )
    document_type = typed_payload["document_type"]
    tag = typed_payload["tag"]
    if not isinstance(document_type, str) or not isinstance(tag, str):
        raise IntentOutputValidationError(
            "intent_output_contract_mismatch",
            "intent output fields must be strings",
        )
    try:
        intent = IntentResult(document_type=document_type, tag=tag)
    except ValidationError as error:
        raise IntentOutputValidationError(
            "intent_output_contract_mismatch",
            "intent output contains an invalid document_type",
        ) from error
    return RouteDecision(intent=intent)

ResultFormat = Literal["text"]
FetchBusinessResult = str
FetchResult = FetchBusinessResult
