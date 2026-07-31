from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai_harness.skills import Skills


class SkillMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    description: str
    enabled: Literal[True] = True
    content_hash: str


class SkillRegistry:
    def __init__(self, skill_root: Path) -> None:
        self._skill_root = skill_root
        self._snapshot = Skills(skill_root)

        descriptions: dict[str, str] = {}

        def collect(capability: AbstractCapability[object]) -> None:
            skill_id = capability.id
            description = capability.description
            if skill_id is None or not isinstance(description, str):
                raise ValueError("Harness skill capability must expose a static id and description")
            descriptions[skill_id] = description

        self._snapshot.apply(collect)

        self._metadata = tuple(
            SkillMetadata(
                id=skill_id,
                description=descriptions[skill_id],
                content_hash=sha256(
                    (skill_root / skill_id / "SKILL.md").read_bytes()
                ).hexdigest(),
            )
            for skill_id in sorted(descriptions)
        )
        self._run_capabilities = {
            skill_id: Skills(skill_root, include=[skill_id]) for skill_id in sorted(descriptions)
        }

    def list_metadata(self) -> tuple[SkillMetadata, ...]:
        return self._metadata

    def for_run(self, skill_id: str) -> Skills:
        try:
            return self._run_capabilities[skill_id]
        except KeyError:
            raise KeyError(f"Unknown skill: {skill_id}") from None
