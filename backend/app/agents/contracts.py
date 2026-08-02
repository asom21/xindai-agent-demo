from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.agents.fetch.models import IntentResult, MaterialType, ThinkingLevel
from app.runtime.events import (
    PublicError,
    RunEvent,
    RunStatus,
    StageSnapshot,
    UsageSnapshot,
)
from app.runtime.model import EffectiveThinking


class AgentId(StrEnum):
    FETCH = "fetch"
    ANALYSIS = "analysis"
    REPORT = "report"


class AgentStatus(StrEnum):
    AVAILABLE = "available"
    COMING_SOON = "coming_soon"


class SkillRole(StrEnum):
    INTENT = "intent"
    BUSINESS = "business"


class AgentDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: AgentId
    name: str = Field(min_length=1, max_length=100)
    status: AgentStatus
    route: str | None = Field(default=None, pattern=r"^/agents/[a-z0-9-]+$")


class AgentCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=200)
    items: list[AgentDescriptor]


class SkillCatalogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    enabled: Literal[True] = True
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    role: SkillRole
    material_types: list[MaterialType]


class SkillCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SkillCatalogItem]


class FetchTestCaseMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=300)
    char_count: int = Field(ge=1)


class FetchTestCaseCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FetchTestCaseMetadata]


class FetchTestCaseContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1)


class StreamingHealthStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heartbeat_interval_ms: int = Field(gt=0)
    stale_after_ms: int = Field(gt=0)


class HealthStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    model_configured: bool
    model: str = Field(min_length=1, max_length=200)
    skill_count: int = Field(ge=0)
    storage: Literal["memory"] = "memory"
    streaming: StreamingHealthStatus


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: PublicError


class PublicRunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    run_id: UUID
    conversation_id: UUID
    status: RunStatus
    started_at: datetime
    duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    requested_thinking: ThinkingLevel
    effective_thinking: EffectiveThinking | None = None
    model_name: str = Field(min_length=1, max_length=200)
    intent: IntentResult | None = None
    selected_skill_id: str | None = Field(default=None, min_length=1, max_length=200)
    intent_stage: StageSnapshot | None = None
    extraction_stage: StageSnapshot | None = None
    events: list[RunEvent]
    usage: UsageSnapshot
    trace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    span_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    logfire_url: HttpUrl | None = None
    error: PublicError | None = None
