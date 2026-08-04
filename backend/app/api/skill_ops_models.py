from pydantic import BaseModel, ConfigDict, Field

from app.agents.contracts import SkillRole
from app.agents.fetch.models import FetchRunRequest


class OpsSkillItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str = Field(min_length=1, max_length=1024)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    builtin: bool
    role: SkillRole
    enabled: bool


class OpsSkillDetail(OpsSkillItem):
    body: str = Field(min_length=1)


class OpsSkillCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent_skill_id: str
    items: list[OpsSkillItem]


class OpsSkillCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str = Field(min_length=1, max_length=1024)
    body: str = Field(min_length=1)
    enabled: bool = True


class OpsSkillSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=1024)
    body: str = Field(min_length=1)
    enabled: bool
    expected_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class OpsExpectedHashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class OpsDebugSkillOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str = Field(min_length=1, max_length=1024)
    body: str = Field(min_length=1)
    enabled: bool


class OpsDebugRunRequest(FetchRunRequest):
    skill_override: OpsDebugSkillOverride | None = None
