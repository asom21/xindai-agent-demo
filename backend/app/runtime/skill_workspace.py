from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Final, Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.runtime.skill_runtime import SkillRuntimeConfigError, SkillRuntimeRegistry
from app.runtime.skills import SkillRegistry

_STABLE_ID_PATTERN: Final = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class SkillWorkspaceInvalidError(RuntimeError):
    """Raised when the active Skill workspace cannot produce a valid snapshot."""


class SkillWorkspaceConflictError(RuntimeError):
    """Raised when an optimistic-lock content hash no longer matches disk."""


class SkillWorkspaceNotFoundError(LookupError):
    """Raised when an editable Skill does not exist."""


class SkillWorkspaceOperationError(RuntimeError):
    """Raised when a requested Skill lifecycle operation is not allowed."""


class EditableSkill(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=_STABLE_ID_PATTERN)
    description: str = Field(min_length=1, max_length=1024)
    body: str = Field(min_length=1)
    role: Literal["intent", "business"]
    enabled: bool
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    builtin: bool


class _SkillDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(pattern=_STABLE_ID_PATTERN)
    description: str = Field(min_length=1, max_length=1024)
    body: str = Field(min_length=1)
    role: Literal["intent", "business"]
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class SkillWorkspaceSnapshot:
    fingerprint: str
    skill_registry: SkillRegistry
    runtime_registry: SkillRuntimeRegistry
    active_root: Path


@dataclass(slots=True)
class DraftSkillWorkspace:
    root: Path
    snapshot: SkillWorkspaceSnapshot

    def close(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)


class SkillWorkspace:
    """Request-safe, hot-reloadable snapshot of frontmatter-based Skills."""

    def __init__(
        self,
        *,
        builtin_skill_root: Path,
        active_root: Path,
    ) -> None:
        self._builtin_skill_root = builtin_skill_root.resolve(strict=True)
        self._active_root = active_root.resolve(strict=False)
        if not self._builtin_skill_root.is_dir():
            raise SkillWorkspaceInvalidError("builtin Skill root is not a directory")
        if (
            self._builtin_skill_root == self._active_root
            or self._builtin_skill_root.is_relative_to(self._active_root)
            or self._active_root.is_relative_to(self._builtin_skill_root)
        ):
            raise SkillWorkspaceInvalidError("builtin and active Skill roots must not overlap")
        self._lock = asyncio.Lock()
        self._snapshot: SkillWorkspaceSnapshot | None = None

    @property
    def active_root(self) -> Path:
        return self._active_root

    async def get_snapshot(self) -> SkillWorkspaceSnapshot:
        async with self._lock:
            return self._get_snapshot_locked()

    async def get_skill(self, skill_id: str) -> EditableSkill:
        async with self._lock:
            self._get_snapshot_locked()
            return self._read_skill(self._active_root, skill_id)

    async def list_skills(self) -> tuple[EditableSkill, ...]:
        async with self._lock:
            snapshot = self._get_snapshot_locked()
            return tuple(
                self._read_skill(self._active_root, metadata.id)
                for metadata in snapshot.skill_registry.list_metadata()
            )

    async def create_skill(
        self,
        *,
        skill_id: str,
        description: str,
        body: str,
        enabled: bool,
    ) -> EditableSkill:
        draft = _SkillDraft(
            skill_id=skill_id,
            description=description,
            body=body,
            role="business",
            enabled=enabled,
        )
        async with self._lock:
            self._get_snapshot_locked()
            target = self._skill_directory(self._active_root, draft.skill_id)
            if target.exists():
                raise SkillWorkspaceConflictError("Skill id already exists")

            def change(candidate_root: Path) -> None:
                self._write_skill_directory(candidate_root, draft)

            self._validate_candidate(change)
            self._replace_skill_directory(self._active_root, draft)
            self._snapshot = None
            return self._read_skill(self._active_root, draft.skill_id)

    async def save_skill(
        self,
        *,
        skill_id: str,
        description: str,
        body: str,
        enabled: bool,
        expected_hash: str,
    ) -> EditableSkill:
        async with self._lock:
            self._get_snapshot_locked()
            current = self._read_skill(self._active_root, skill_id)
            draft = _SkillDraft(
                skill_id=skill_id,
                description=description,
                body=body,
                role=current.role,
                enabled=enabled,
            )
            self._require_expected_hash(current.content_hash, expected_hash)

            def change(candidate_root: Path) -> None:
                self._write_skill_directory(candidate_root, draft, replace=True)

            self._validate_candidate(change)
            self._replace_skill_directory(self._active_root, draft)
            self._snapshot = None
            return self._read_skill(self._active_root, draft.skill_id)

    async def delete_skill(
        self,
        skill_id: str,
        *,
        expected_hash: str | None = None,
    ) -> None:
        async with self._lock:
            snapshot = self._get_snapshot_locked()
            current = self._read_skill(self._active_root, skill_id)
            if expected_hash is not None:
                self._require_expected_hash(current.content_hash, expected_hash)
            if current.id == snapshot.runtime_registry.intent_skill_id:
                raise SkillWorkspaceOperationError("intent Skill cannot be deleted")
            if current.builtin:
                raise SkillWorkspaceOperationError(
                    "builtin Skill cannot be deleted; disable it instead"
                )

            def change(candidate_root: Path) -> None:
                shutil.rmtree(self._skill_directory(candidate_root, current.id))

            self._validate_candidate(change)
            target = self._skill_directory(self._active_root, current.id).resolve(strict=True)
            if not target.is_relative_to(self._active_root):
                raise SkillWorkspaceOperationError("Skill path escapes active workspace")
            shutil.rmtree(target)
            self._snapshot = None

    async def restore_builtin(
        self,
        skill_id: str,
        *,
        expected_hash: str,
    ) -> EditableSkill:
        async with self._lock:
            self._get_snapshot_locked()
            current = self._read_skill(self._active_root, skill_id)
            self._require_expected_hash(current.content_hash, expected_hash)
            builtin_directory = self._skill_directory(self._builtin_skill_root, skill_id)
            if not self._is_skill_directory(builtin_directory):
                raise SkillWorkspaceOperationError("custom Skill has no builtin version")
            def change(candidate_root: Path) -> None:
                target = self._skill_directory(candidate_root, skill_id)
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(builtin_directory, target)

            self._validate_candidate(change)
            self._replace_skill_directory_from(builtin_directory, self._active_root, skill_id)
            self._snapshot = None
            return self._read_skill(self._active_root, skill_id)

    async def create_draft_snapshot(
        self,
        *,
        skill_id: str | None = None,
        description: str | None = None,
        body: str | None = None,
        enabled: bool | None = None,
    ) -> DraftSkillWorkspace:
        provided = (skill_id, description, body, enabled)
        if any(value is not None for value in provided) and not all(
            value is not None for value in provided
        ):
            raise SkillWorkspaceInvalidError("draft Skill override is incomplete")
        async with self._lock:
            self._get_snapshot_locked()
            draft = None
            if skill_id is not None:
                assert description is not None and body is not None and enabled is not None
                current = self._read_skill(self._active_root, skill_id)
                draft = _SkillDraft(
                    skill_id=skill_id,
                    description=description,
                    body=body,
                    role=current.role,
                    enabled=enabled,
                )
            root = Path(
                tempfile.mkdtemp(
                    prefix=".fetch-skills-debug-",
                    dir=self._active_root.parent,
                )
            )
            try:
                shutil.copytree(self._active_root, root, dirs_exist_ok=True)
                if draft is not None:
                    self._write_skill_directory(root, draft, replace=True)
                snapshot = self._build_snapshot_for_root(root)
                return DraftSkillWorkspace(root=root, snapshot=snapshot)
            except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
                if root.exists():
                    shutil.rmtree(root)
                raise SkillWorkspaceInvalidError("draft Skill configuration is invalid") from exc

    def _get_snapshot_locked(self) -> SkillWorkspaceSnapshot:
        self._initialize_if_empty()
        self._migrate_runtime_sidecars_if_needed()
        self._synchronize_missing_builtin_skills()
        fingerprint = self._fingerprint()
        if self._snapshot is not None and self._snapshot.fingerprint == fingerprint:
            return self._snapshot
        snapshot = self._build_snapshot(fingerprint)
        if self._fingerprint() != fingerprint:
            raise SkillWorkspaceInvalidError(
                "Skill workspace changed while a runtime snapshot was being built"
            )
        self._snapshot = snapshot
        return snapshot

    def _initialize_if_empty(self) -> None:
        if self._active_root.exists():
            if not self._active_root.is_dir():
                raise SkillWorkspaceInvalidError("active Skill workspace is not a directory")
            if any(self._active_root.iterdir()):
                return
        parent = self._active_root.parent
        parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".fetch-skills-init-", dir=parent))
        try:
            for child in self._builtin_skill_root.iterdir():
                if self._is_skill_directory(child):
                    shutil.copytree(child, staging / child.name)
            self._build_snapshot_for_root(staging)
            if self._active_root.exists():
                self._active_root.rmdir()
            os.replace(staging, self._active_root)
        except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError(
                "unable to initialize active Skill workspace"
            ) from exc
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def _migrate_runtime_sidecars_if_needed(self) -> None:
        if not any(self._active_root.glob("*/runtime.yml")):
            return
        parent = self._active_root.parent
        staging = Path(tempfile.mkdtemp(prefix=".fetch-skills-frontmatter-", dir=parent))
        try:
            for child in sorted(self._active_root.iterdir(), key=lambda path: path.name):
                if not child.is_dir() or not (child / "SKILL.md").is_file():
                    continue
                builtin = self._skill_directory(self._builtin_skill_root, child.name)
                if self._is_skill_directory(builtin):
                    shutil.copytree(builtin, staging / child.name)
                    continue
                runtime_file = child / "runtime.yml"
                if not runtime_file.is_file():
                    raise SkillWorkspaceInvalidError(
                        "legacy custom Skill runtime configuration is missing"
                    )
                loaded_runtime: object = yaml.safe_load(
                    runtime_file.read_text(encoding="utf-8")
                )
                if not isinstance(loaded_runtime, dict):
                    raise SkillWorkspaceInvalidError("legacy custom Skill runtime is invalid")
                runtime = cast(dict[str, object], loaded_runtime)
                role = runtime.get("role")
                enabled = runtime.get("enabled")
                if role not in {"intent", "business"} or not isinstance(enabled, bool):
                    raise SkillWorkspaceInvalidError("legacy custom Skill runtime is invalid")
                description, body = self._parse_legacy_skill(
                    (child / "SKILL.md").read_text(encoding="utf-8"),
                    expected_id=child.name,
                )
                self._write_skill_directory(
                    staging,
                    _SkillDraft(
                        skill_id=child.name,
                        description=description,
                        body=body,
                        role=cast(Literal["intent", "business"], role),
                        enabled=enabled,
                    ),
                )
            self._build_snapshot_for_root(staging)
            self._replace_workspace_directory(staging)
        except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError(
                "unable to migrate Skill runtime sidecars"
            ) from exc
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def _synchronize_missing_builtin_skills(self) -> None:
        missing: list[Path] = []
        for builtin in sorted(self._builtin_skill_root.iterdir(), key=lambda path: path.name):
            if not self._is_skill_directory(builtin):
                continue
            active = self._skill_directory(self._active_root, builtin.name)
            if active.exists():
                if not self._is_skill_directory(active):
                    raise SkillWorkspaceInvalidError(
                        f"active path {builtin.name!r} conflicts with builtin Skill"
                    )
                continue
            missing.append(builtin)
        if not missing:
            return

        parent = self._active_root.parent
        staging = Path(tempfile.mkdtemp(prefix=".fetch-skills-sync-", dir=parent))
        try:
            shutil.copytree(self._active_root, staging, dirs_exist_ok=True)
            for builtin in missing:
                shutil.copytree(builtin, staging / builtin.name)
            self._build_snapshot_for_root(staging)
            self._replace_workspace_directory(staging)
        except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError(
                "unable to synchronize builtin Skills"
            ) from exc
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def _fingerprint(self) -> str:
        return self._fingerprint_root(self._active_root)

    def _fingerprint_root(self, root: Path) -> str:
        digest = sha256()
        try:
            for path in self._skill_files(root):
                relative_path = path.relative_to(root).as_posix()
                digest.update(relative_path.encode("utf-8"))
                digest.update(b"\0")
                digest.update(path.read_bytes())
                digest.update(b"\0")
        except (OSError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError("unable to read active Skill workspace") from exc
        return digest.hexdigest()

    def _skill_files(self, root: Path) -> list[Path]:
        files: list[Path] = []
        for child in sorted(root.iterdir(), key=lambda path: path.name):
            if not child.is_dir():
                continue
            skill_file = child / "SKILL.md"
            if not skill_file.is_file():
                continue
            resolved = skill_file.resolve(strict=True)
            if not resolved.is_relative_to(root):
                raise SkillWorkspaceInvalidError("Skill path escapes active workspace")
            files.append(resolved)
        if not files:
            raise SkillWorkspaceInvalidError("active Skill workspace is empty")
        return files

    def _build_snapshot(self, fingerprint: str) -> SkillWorkspaceSnapshot:
        snapshot = self._build_snapshot_for_root(self._active_root)
        return SkillWorkspaceSnapshot(
            fingerprint=fingerprint,
            skill_registry=snapshot.skill_registry,
            runtime_registry=snapshot.runtime_registry,
            active_root=self._active_root,
        )

    def _build_snapshot_for_root(self, root: Path) -> SkillWorkspaceSnapshot:
        try:
            skill_registry = SkillRegistry(root)
            runtime_registry = SkillRuntimeRegistry(root, skill_registry)
            fingerprint = self._fingerprint_root(root)
        except SkillRuntimeConfigError as exc:
            raise SkillWorkspaceInvalidError("invalid Skill runtime configuration") from exc
        except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError("invalid Skill configuration") from exc
        return SkillWorkspaceSnapshot(
            fingerprint=fingerprint,
            skill_registry=skill_registry,
            runtime_registry=runtime_registry,
            active_root=root,
        )

    def _validate_candidate(self, change: Callable[[Path], None]) -> None:
        candidate_root = Path(
            tempfile.mkdtemp(
                prefix=".fetch-skills-validate-",
                dir=self._active_root.parent,
            )
        )
        try:
            shutil.copytree(self._active_root, candidate_root, dirs_exist_ok=True)
            change(candidate_root)
            self._build_snapshot_for_root(candidate_root)
        except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
            raise SkillWorkspaceInvalidError(
                "candidate Skill configuration is invalid"
            ) from exc
        finally:
            if candidate_root.exists():
                shutil.rmtree(candidate_root)

    def _read_skill(self, root: Path, skill_id: str) -> EditableSkill:
        try:
            _SkillDraft(
                skill_id=skill_id,
                description="placeholder",
                body="placeholder",
                role="business",
            )
        except ValueError as exc:
            raise SkillWorkspaceNotFoundError("Skill does not exist") from exc
        skill_file = self._skill_file(root, skill_id)
        if not skill_file.is_file():
            raise SkillWorkspaceNotFoundError("Skill does not exist")
        skill_bytes = skill_file.read_bytes()
        description, body, role, enabled = self._parse_skill(
            skill_bytes.decode("utf-8"),
            expected_id=skill_id,
        )
        return EditableSkill(
            id=skill_id,
            description=description,
            body=body,
            role=role,
            enabled=enabled,
            content_hash=sha256(skill_bytes).hexdigest(),
            builtin=self._is_skill_directory(
                self._skill_directory(self._builtin_skill_root, skill_id)
            ),
        )

    @staticmethod
    def _skill_directory(root: Path, skill_id: str) -> Path:
        return root / skill_id

    @classmethod
    def _skill_file(cls, root: Path, skill_id: str) -> Path:
        return cls._skill_directory(root, skill_id) / "SKILL.md"

    @staticmethod
    def _is_skill_directory(path: Path) -> bool:
        return (path / "SKILL.md").is_file()

    @staticmethod
    def _parse_skill(
        content: str,
        *,
        expected_id: str,
    ) -> tuple[str, str, Literal["intent", "business"], bool]:
        lines = content.splitlines()
        if len(lines) < 4 or lines[0].strip() != "---":
            raise SkillWorkspaceInvalidError("Skill frontmatter is missing")
        try:
            closing_index = next(
                index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"
            )
        except StopIteration as exc:
            raise SkillWorkspaceInvalidError("Skill frontmatter is incomplete") from exc
        loaded_metadata: object = yaml.safe_load("\n".join(lines[1:closing_index]))
        if not isinstance(loaded_metadata, dict):
            raise SkillWorkspaceInvalidError("Skill frontmatter id does not match directory")
        metadata = cast(dict[str, object], loaded_metadata)
        if metadata.get("name") != expected_id:
            raise SkillWorkspaceInvalidError("Skill frontmatter id does not match directory")
        description = metadata.get("description")
        if not isinstance(description, str) or not description.strip():
            raise SkillWorkspaceInvalidError("Skill description is missing")
        body = "\n".join(lines[closing_index + 1 :]).strip()
        if not body:
            raise SkillWorkspaceInvalidError("Skill body is empty")
        runtime_metadata = metadata.get("metadata")
        if not isinstance(runtime_metadata, dict):
            raise SkillWorkspaceInvalidError("Skill runtime metadata is missing")
        runtime_metadata = cast(dict[str, object], runtime_metadata)
        role = runtime_metadata.get("role")
        enabled = runtime_metadata.get("enabled")
        if role not in {"intent", "business"} or not isinstance(enabled, bool):
            raise SkillWorkspaceInvalidError("Skill runtime metadata is invalid")
        return description, body, cast(Literal["intent", "business"], role), enabled

    @staticmethod
    def _parse_legacy_skill(content: str, *, expected_id: str) -> tuple[str, str]:
        lines = content.splitlines()
        if len(lines) < 4 or lines[0].strip() != "---":
            raise SkillWorkspaceInvalidError("Skill frontmatter is missing")
        try:
            closing = next(
                index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"
            )
        except StopIteration as exc:
            raise SkillWorkspaceInvalidError("Skill frontmatter is incomplete") from exc
        loaded_metadata: object = yaml.safe_load("\n".join(lines[1:closing]))
        if not isinstance(loaded_metadata, dict):
            raise SkillWorkspaceInvalidError("Skill frontmatter id does not match directory")
        metadata = cast(dict[str, object], loaded_metadata)
        if metadata.get("name") != expected_id:
            raise SkillWorkspaceInvalidError("Skill frontmatter id does not match directory")
        description = metadata.get("description")
        body = "\n".join(lines[closing + 1 :]).strip()
        if not isinstance(description, str) or not description.strip() or not body:
            raise SkillWorkspaceInvalidError("Skill content is incomplete")
        return description, body

    @staticmethod
    def _serialize_skill(draft: _SkillDraft) -> bytes:
        metadata = yaml.safe_dump(
            {
                "name": draft.skill_id,
                "description": draft.description,
                "metadata": {"role": draft.role, "enabled": draft.enabled},
            },
            allow_unicode=True,
            sort_keys=False,
        ).strip()
        return f"---\n{metadata}\n---\n\n{draft.body.strip()}\n".encode()

    @classmethod
    def _write_skill_directory(
        cls,
        root: Path,
        draft: _SkillDraft,
        *,
        replace: bool = False,
    ) -> None:
        target = cls._skill_directory(root, draft.skill_id)
        if replace and target.exists():
            shutil.rmtree(target)
        target.mkdir()
        (target / "SKILL.md").write_bytes(cls._serialize_skill(draft))

    @classmethod
    def _replace_skill_directory(cls, root: Path, draft: _SkillDraft) -> None:
        staging = Path(tempfile.mkdtemp(prefix=f".{draft.skill_id}-", dir=root))
        try:
            (staging / "SKILL.md").write_bytes(cls._serialize_skill(draft))
            target = cls._skill_directory(root, draft.skill_id)
            if not target.exists():
                os.replace(staging, target)
                return
            backup = Path(tempfile.mkdtemp(prefix=f".{draft.skill_id}-backup-", dir=root))
            backup.rmdir()
            os.replace(target, backup)
            try:
                os.replace(staging, target)
            except OSError:
                os.replace(backup, target)
                raise
            shutil.rmtree(backup)
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    @classmethod
    def _replace_skill_directory_from(
        cls,
        source: Path,
        root: Path,
        skill_id: str,
    ) -> None:
        staging = Path(tempfile.mkdtemp(prefix=f".{skill_id}-", dir=root))
        shutil.rmtree(staging)
        try:
            shutil.copytree(source, staging)
            target = cls._skill_directory(root, skill_id)
            backup = Path(tempfile.mkdtemp(prefix=f".{skill_id}-backup-", dir=root))
            backup.rmdir()
            os.replace(target, backup)
            try:
                os.replace(staging, target)
            except OSError:
                os.replace(backup, target)
                raise
            shutil.rmtree(backup)
        finally:
            if staging.exists():
                shutil.rmtree(staging)

    def _replace_workspace_directory(self, staging: Path) -> None:
        parent = self._active_root.parent
        backup = Path(tempfile.mkdtemp(prefix=".fetch-skills-backup-", dir=parent))
        backup.rmdir()
        os.replace(self._active_root, backup)
        try:
            os.replace(staging, self._active_root)
        except OSError:
            os.replace(backup, self._active_root)
            raise
        shutil.rmtree(backup)

    @staticmethod
    def _require_expected_hash(current_hash: str, expected_hash: str) -> None:
        if current_hash != expected_hash:
            raise SkillWorkspaceConflictError("content has changed on disk")
