import shutil
from pathlib import Path

import pytest

from app.runtime.skill_workspace import SkillWorkspace, SkillWorkspaceInvalidError


@pytest.fixture
def builtin_skill_root() -> Path:
    return Path(__file__).resolve().parents[2] / "skills" / "fetch"


def _write_skill(
    root: Path,
    skill_id: str,
    *,
    role: str = "business",
    enabled: bool = True,
    body: str = "处理材料",
) -> None:
    skill_root = root / skill_id
    skill_root.mkdir(parents=True)
    (skill_root / "SKILL.md").write_text(
        "---\n"
        f"name: {skill_id}\n"
        f"description: {skill_id} description\n"
        "metadata:\n"
        f"  role: {role}\n"
        f"  enabled: {'true' if enabled else 'false'}\n"
        "---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("relationship", ["same", "active-inside", "builtin-inside"])
def test_workspace_rejects_equal_or_nested_roots(
    tmp_path: Path,
    relationship: str,
) -> None:
    builtin = tmp_path / "builtin"
    builtin.mkdir()
    active = tmp_path / "active"
    if relationship == "same":
        active = builtin
    elif relationship == "active-inside":
        active = builtin / "active"
    else:
        active.mkdir()
        builtin = active / "builtin"
        builtin.mkdir()

    with pytest.raises(SkillWorkspaceInvalidError, match="must not overlap"):
        SkillWorkspace(builtin_skill_root=builtin, active_root=active)


@pytest.mark.asyncio
async def test_empty_active_workspace_is_initialized_once_from_builtin(
    tmp_path: Path,
    builtin_skill_root: Path,
) -> None:
    active_root = tmp_path / "agent-skills" / "fetch"
    workspace = SkillWorkspace(
        builtin_skill_root=builtin_skill_root,
        active_root=active_root,
    )

    first = await workspace.get_snapshot()
    edited_skill = active_root / "document-type-routing" / "SKILL.md"
    edited_skill.write_text(
        edited_skill.read_text(encoding="utf-8") + "\n产品在线修改\n",
        encoding="utf-8",
    )

    restarted = SkillWorkspace(
        builtin_skill_root=builtin_skill_root,
        active_root=active_root,
    )
    second = await restarted.get_snapshot()

    assert not (active_root / "routes.yml").exists()
    assert not any(active_root.glob("*/runtime.yml"))
    assert len(first.skill_registry.list_metadata()) == 13
    assert first.runtime_registry.intent_skill_id == "document-type-routing"
    assert "产品在线修改" in edited_skill.read_text(encoding="utf-8")
    assert second.fingerprint != first.fingerprint


@pytest.mark.asyncio
async def test_nonempty_active_workspace_backfills_missing_builtin_skills(
    tmp_path: Path,
) -> None:
    builtin_root = tmp_path / "builtin"
    active_root = tmp_path / "active"
    _write_skill(builtin_root, "intent-routing", role="intent")
    _write_skill(builtin_root, "existing-business")
    _write_skill(builtin_root, "new-business")
    _write_skill(active_root, "intent-routing", role="intent")
    _write_skill(active_root, "existing-business")

    workspace = SkillWorkspace(
        builtin_skill_root=builtin_root,
        active_root=active_root,
    )
    snapshot = await workspace.get_snapshot()

    assert {item.id for item in snapshot.skill_registry.list_metadata()} == {
        "intent-routing",
        "existing-business",
        "new-business",
    }
    assert (active_root / "new-business" / "SKILL.md").read_bytes() == (
        builtin_root / "new-business" / "SKILL.md"
    ).read_bytes()


@pytest.mark.asyncio
async def test_builtin_backfill_preserves_online_edits_custom_skills_and_disabled_state(
    tmp_path: Path,
) -> None:
    builtin_root = tmp_path / "builtin"
    active_root = tmp_path / "active"
    _write_skill(builtin_root, "intent-routing", role="intent")
    _write_skill(builtin_root, "existing-business", body="内置正文")
    _write_skill(builtin_root, "new-business")
    _write_skill(active_root, "intent-routing", role="intent", body="在线意图规则")
    _write_skill(
        active_root,
        "existing-business",
        enabled=False,
        body="在线修改后的正文",
    )
    _write_skill(active_root, "custom-business", body="在线新增正文")
    preserved = {
        path.relative_to(active_root): path.read_bytes()
        for path in active_root.glob("*/SKILL.md")
    }

    workspace = SkillWorkspace(
        builtin_skill_root=builtin_root,
        active_root=active_root,
    )
    snapshot = await workspace.get_snapshot()

    assert {item.id for item in snapshot.skill_registry.list_metadata()} == {
        "intent-routing",
        "existing-business",
        "new-business",
        "custom-business",
    }
    for relative_path, expected in preserved.items():
        assert (active_root / relative_path).read_bytes() == expected
    existing = next(
        item
        for item in snapshot.skill_registry.list_metadata()
        if item.id == "existing-business"
    )
    assert existing.enabled is False
    assert "existing-business" not in snapshot.runtime_registry.enabled_business_skill_ids()


@pytest.mark.asyncio
async def test_builtin_backfill_validates_all_missing_skills_before_replacing_workspace(
    tmp_path: Path,
) -> None:
    builtin_root = tmp_path / "builtin"
    active_root = tmp_path / "active"
    _write_skill(builtin_root, "intent-routing", role="intent")
    _write_skill(builtin_root, "a-valid-business")
    _write_skill(active_root, "intent-routing", role="intent", body="活动目录原文")
    invalid_root = builtin_root / "z-invalid-business"
    invalid_root.mkdir()
    (invalid_root / "SKILL.md").write_text("缺少 frontmatter\n", encoding="utf-8")
    original = (active_root / "intent-routing" / "SKILL.md").read_bytes()

    workspace = SkillWorkspace(
        builtin_skill_root=builtin_root,
        active_root=active_root,
    )

    with pytest.raises(SkillWorkspaceInvalidError, match="synchronize builtin Skills"):
        await workspace.get_snapshot()

    assert (active_root / "intent-routing" / "SKILL.md").read_bytes() == original
    assert not (active_root / "a-valid-business").exists()
    assert not (active_root / "z-invalid-business").exists()


@pytest.mark.asyncio
async def test_builtin_backfill_rejects_conflicting_non_skill_directory(
    tmp_path: Path,
) -> None:
    builtin_root = tmp_path / "builtin"
    active_root = tmp_path / "active"
    _write_skill(builtin_root, "intent-routing", role="intent")
    _write_skill(builtin_root, "new-business")
    _write_skill(active_root, "intent-routing", role="intent")
    conflict = active_root / "new-business"
    conflict.mkdir()
    (conflict / "README.md").write_text("不能覆盖", encoding="utf-8")

    workspace = SkillWorkspace(
        builtin_skill_root=builtin_root,
        active_root=active_root,
    )

    with pytest.raises(SkillWorkspaceInvalidError, match="conflicts with builtin Skill"):
        await workspace.get_snapshot()

    assert (conflict / "README.md").read_text(encoding="utf-8") == "不能覆盖"
    assert not (conflict / "SKILL.md").exists()


@pytest.mark.asyncio
async def test_unchanged_workspace_reuses_snapshot_and_disk_edit_hot_reloads(
    tmp_path: Path,
    builtin_skill_root: Path,
) -> None:
    active_root = tmp_path / "agent-skills" / "fetch"
    workspace = SkillWorkspace(
        builtin_skill_root=builtin_skill_root,
        active_root=active_root,
    )

    first = await workspace.get_snapshot()
    unchanged = await workspace.get_snapshot()
    skill_file = active_root / "id-card-extraction" / "SKILL.md"
    skill_file.write_text(
        skill_file.read_text(encoding="utf-8") + "\n热更新规则\n",
        encoding="utf-8",
    )
    changed = await workspace.get_snapshot()

    assert unchanged is first
    assert changed is not first
    assert changed.fingerprint != first.fingerprint
    assert changed.skill_registry.for_run("id-card-extraction") is not first.skill_registry.for_run(
        "id-card-extraction"
    )


@pytest.mark.asyncio
async def test_invalid_disk_hot_reload_fails_instead_of_using_old_snapshot(
    tmp_path: Path,
    builtin_skill_root: Path,
) -> None:
    active_root = tmp_path / "agent-skills" / "fetch"
    workspace = SkillWorkspace(
        builtin_skill_root=builtin_skill_root,
        active_root=active_root,
    )
    await workspace.get_snapshot()
    skill_file = active_root / "id-card-extraction" / "SKILL.md"
    skill_file.write_text(
        skill_file.read_text(encoding="utf-8").replace("role: business", "role: invalid"),
        encoding="utf-8",
    )

    with pytest.raises(SkillWorkspaceInvalidError, match="Skill configuration"):
        await workspace.get_snapshot()


@pytest.mark.asyncio
async def test_legacy_runtime_sidecars_are_migrated_to_frontmatter(
    tmp_path: Path,
    builtin_skill_root: Path,
) -> None:
    active_root = tmp_path / "agent-skills" / "fetch"
    active_root.mkdir(parents=True)
    for child in builtin_skill_root.iterdir():
        if child.is_dir() and (child / "SKILL.md").is_file():
            target = active_root / child.name
            target.mkdir()
            shutil.copy2(child / "SKILL.md", target / "SKILL.md")
            (target / "runtime.yml").write_text(
                "version: 1\n"
                f"role: {'intent' if child.name == 'document-type-routing' else 'business'}\n"
                "enabled: true\n",
                encoding="utf-8",
            )

    workspace = SkillWorkspace(
        builtin_skill_root=builtin_skill_root,
        active_root=active_root,
    )
    snapshot = await workspace.get_snapshot()

    assert not any(active_root.glob("*/runtime.yml"))
    assert snapshot.runtime_registry.intent_skill_id == "document-type-routing"
    assert "id-card-extraction" in snapshot.runtime_registry.enabled_business_skill_ids()
