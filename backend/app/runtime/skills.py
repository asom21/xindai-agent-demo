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


def _read_skill_hashes(skill_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for child in skill_root.iterdir():
        if not child.is_dir():
            continue
        skill_file = child / "SKILL.md"
        if not skill_file.is_file():
            continue
        resolved_file = skill_file.resolve(strict=True)
        if not resolved_file.is_relative_to(skill_root):
            raise ValueError(f"Skill path escapes root: {child.name}: {skill_file}")
        hashes[child.name] = sha256(resolved_file.read_bytes()).hexdigest()
    return hashes


def _collect_leaf_descriptions(capability: Skills) -> dict[str, str]:
    descriptions: dict[str, str] = {}

    def collect(leaf: AbstractCapability[object]) -> None:
        skill_id = leaf.id
        description = leaf.description
        if skill_id is None or not isinstance(description, str):
            raise ValueError("Harness skill capability must expose a static id and description")
        if skill_id in descriptions:
            raise ValueError(f"Duplicate Harness skill capability id: {skill_id}")
        descriptions[skill_id] = description

    capability.apply(collect)
    return descriptions


class SkillRegistry:
    def __init__(self, skill_root: Path) -> None:
        resolved_root = skill_root.resolve(strict=True)
        if not resolved_root.is_dir():
            raise NotADirectoryError(f"Skill root is not a directory: {resolved_root}")

        before_hashes = _read_skill_hashes(resolved_root)
        descriptions = _collect_leaf_descriptions(Skills(resolved_root))
        if set(descriptions) != set(before_hashes):
            raise RuntimeError(
                "Harness skill ids do not match skill files: "
                f"capabilities={sorted(descriptions)}, files={sorted(before_hashes)}"
            )

        run_capabilities: dict[str, Skills] = {}
        run_ids: set[str] = set()
        for skill_id in sorted(descriptions):
            run_capability = Skills(resolved_root, include=[skill_id])
            run_descriptions = _collect_leaf_descriptions(run_capability)
            if set(run_descriptions) != {skill_id}:
                raise RuntimeError(
                    f"Run capability for {skill_id} must contain exactly that skill; "
                    f"found={sorted(run_descriptions)}"
                )
            if run_descriptions[skill_id] != descriptions[skill_id]:
                raise RuntimeError(f"Run capability description changed for skill: {skill_id}")
            run_capabilities[skill_id] = run_capability
            run_ids.add(skill_id)

        after_hashes = _read_skill_hashes(resolved_root)
        if before_hashes != after_hashes:
            changed_ids = sorted(
                set(before_hashes) ^ set(after_hashes)
                | {
                    skill_id
                    for skill_id in set(before_hashes) & set(after_hashes)
                    if before_hashes[skill_id] != after_hashes[skill_id]
                }
            )
            raise RuntimeError(
                "Skill files changed during registry initialization: " + ", ".join(changed_ids)
            )
        if set(descriptions) != set(after_hashes) or set(descriptions) != run_ids:
            raise RuntimeError("Skill registry snapshot ids are inconsistent")

        self._metadata = tuple(
            SkillMetadata(
                id=skill_id,
                description=descriptions[skill_id],
                content_hash=after_hashes[skill_id],
            )
            for skill_id in sorted(descriptions)
        )
        self._run_capabilities = run_capabilities

    def list_metadata(self) -> tuple[SkillMetadata, ...]:
        return self._metadata

    def for_run(self, skill_id: str) -> Skills:
        try:
            return self._run_capabilities[skill_id]
        except KeyError:
            raise KeyError(f"Unknown skill: {skill_id}") from None
