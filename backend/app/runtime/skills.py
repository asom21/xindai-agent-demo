from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai_harness.skills import Skills


class SkillMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    description: str
    role: Literal["intent", "business"]
    enabled: bool
    content_hash: str


@dataclass(frozen=True)
class _SkillSource:
    metadata: SkillMetadata
    body: str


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


def _read_frontmatter(skill_file: Path) -> tuple[dict[str, object], str]:
    lines = skill_file.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        raise ValueError(f"Skill file must start with frontmatter: {skill_file}")
    try:
        closing = next(index for index, line in enumerate(lines[1:], 1) if line == "---")
    except StopIteration:
        raise ValueError(f"Skill frontmatter is not closed: {skill_file}") from None
    raw = yaml.safe_load("\n".join(lines[1:closing]))
    if not isinstance(raw, dict):
        raise ValueError(f"Skill frontmatter must be a mapping: {skill_file}")
    body = "\n".join(lines[closing + 1 :]).strip()
    return cast(dict[str, object], raw), body


def _skill_runtime_metadata(
    frontmatter: dict[str, object],
    skill_id: str,
) -> tuple[Literal["intent", "business"], bool]:
    metadata = frontmatter.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError(f"Skill runtime metadata is missing for {skill_id}")
    typed_metadata = cast(dict[str, object], metadata)
    role = typed_metadata.get("role")
    enabled = typed_metadata.get("enabled")
    if role not in {"intent", "business"} or not isinstance(enabled, bool):
        raise ValueError(f"Skill runtime metadata is invalid for {skill_id}")
    return cast(Literal["intent", "business"], role), enabled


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

        sources: dict[str, _SkillSource] = {}
        for skill_id, description in descriptions.items():
            frontmatter, body = _read_frontmatter(resolved_root / skill_id / "SKILL.md")
            role, enabled = _skill_runtime_metadata(frontmatter, skill_id)
            sources[skill_id] = _SkillSource(
                metadata=SkillMetadata(
                    id=skill_id,
                    description=description,
                    role=role,
                    enabled=enabled,
                    content_hash=before_hashes[skill_id],
                ),
                body=body,
            )

        enabled_intents = [
            skill_id
            for skill_id, source in sources.items()
            if source.metadata.role == "intent" and source.metadata.enabled
        ]
        if len(enabled_intents) != 1:
            raise ValueError("exactly one enabled intent Skill is required")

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

        self._root = resolved_root
        self._sources = sources
        self._metadata = tuple(sources[skill_id].metadata for skill_id in sorted(sources))
        self._run_capabilities = run_capabilities

    def list_metadata(self) -> tuple[SkillMetadata, ...]:
        return self._metadata

    def for_run(self, skill_id: str) -> Skills:
        try:
            return self._run_capabilities[skill_id]
        except KeyError:
            raise KeyError(f"Unknown skill: {skill_id}") from None

    @property
    def intent_skill_id(self) -> str:
        return next(
            item.id
            for item in self._metadata
            if item.role == "intent" and item.enabled
        )

    @property
    def enabled_business_skill_ids(self) -> tuple[str, ...]:
        return tuple(
            item.id
            for item in self._metadata
            if item.role == "business" and item.enabled
        )

    def instructions(self, skill_id: str) -> str:
        try:
            return self._sources[skill_id].body
        except KeyError:
            raise KeyError(f"Unknown skill: {skill_id}") from None

    def enabled_business_capabilities(self) -> Skills:
        return Skills(self._root, include=self.enabled_business_skill_ids)

    def business_capabilities(self) -> Skills:
        return self.enabled_business_capabilities()
