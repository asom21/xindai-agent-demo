from pathlib import Path

import pytest

from app.runtime.skill_workspace import (
    SkillWorkspace,
    SkillWorkspaceConflictError,
    SkillWorkspaceInvalidError,
    SkillWorkspaceOperationError,
)


@pytest.fixture
def backend_root() -> Path:
    return Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_create_and_save_business_skill_uses_frontmatter_only(
    tmp_path: Path,
    backend_root: Path,
) -> None:
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )

    created = await workspace.create_skill(
        skill_id="business-license-extraction",
        description="处理Business_License营业执照",
        body="# 营业执照\n\n提取登记字段。",
        enabled=False,
    )
    saved = await workspace.save_skill(
        skill_id=created.id,
        description=created.description,
        body=created.body + "\n补充规则。",
        enabled=True,
        expected_hash=created.content_hash,
    )

    assert saved.enabled is True
    assert saved.role == "business"
    assert not (workspace.active_root / saved.id / "runtime.yml").exists()
    assert "enabled: true" in (workspace.active_root / saved.id / "SKILL.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.asyncio
async def test_save_rejects_stale_hash(tmp_path: Path, backend_root: Path) -> None:
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )
    current = await workspace.get_skill("id-card-extraction")
    await workspace.save_skill(
        skill_id=current.id,
        description=current.description + "更新",
        body=current.body,
        enabled=current.enabled,
        expected_hash=current.content_hash,
    )

    with pytest.raises(SkillWorkspaceConflictError):
        await workspace.save_skill(
            skill_id=current.id,
            description=current.description,
            body=current.body,
            enabled=current.enabled,
            expected_hash=current.content_hash,
        )


@pytest.mark.asyncio
async def test_intent_skill_cannot_be_disabled(tmp_path: Path, backend_root: Path) -> None:
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )
    current = await workspace.get_skill("document-type-routing")

    with pytest.raises(SkillWorkspaceInvalidError):
        await workspace.save_skill(
            skill_id=current.id,
            description=current.description,
            body=current.body,
            enabled=False,
            expected_hash=current.content_hash,
        )


@pytest.mark.asyncio
async def test_builtin_business_skill_must_be_disabled_instead_of_deleted(
    tmp_path: Path,
    backend_root: Path,
) -> None:
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )
    current = await workspace.get_skill("train-ticket-extraction")

    with pytest.raises(SkillWorkspaceOperationError, match="disable it instead"):
        await workspace.delete_skill(current.id, expected_hash=current.content_hash)

    assert (workspace.active_root / current.id / "SKILL.md").is_file()
