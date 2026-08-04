from pathlib import Path

from app.runtime.skills import SkillRegistry


class SkillRuntimeConfigError(ValueError):
    """Raised when a Skill snapshot cannot provide a valid runtime catalog."""


class SkillRuntimeRegistry:
    """Compatibility facade over the frontmatter-based immutable Skill snapshot."""

    def __init__(self, skill_root: Path, skill_registry: SkillRegistry) -> None:
        self._root = skill_root.resolve(strict=True)
        self._skill_registry = skill_registry

    @property
    def intent_skill_id(self) -> str:
        return self._skill_registry.intent_skill_id

    def enabled_business_skill_ids(self) -> tuple[str, ...]:
        return self._skill_registry.enabled_business_skill_ids
