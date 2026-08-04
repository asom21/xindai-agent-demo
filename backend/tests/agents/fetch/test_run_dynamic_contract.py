from pathlib import Path

from app.agents.fetch.models import RouteDecision
from app.runtime.skills import SkillRegistry


def _write_skill(root: Path, skill_id: str, role: str, enabled: bool = True) -> None:
    skill_root = root / skill_id
    skill_root.mkdir()
    (skill_root / "SKILL.md").write_text(
        "---\n"
        f"name: {skill_id}\n"
        f"description: {skill_id} description\n"
        "metadata:\n"
        f"  role: {role}\n"
        f"  enabled: {'true' if enabled else 'false'}\n"
        "---\n\n"
        f"# {skill_id}\n",
        encoding="utf-8",
    )


def test_route_decision_contains_only_intent() -> None:
    decision = RouteDecision.model_validate(
        {
            "decision": "route",
            "intent": {
                "document_type": "Business_License",
                "tag": "",
            },
        }
    )

    assert decision.model_dump() == {
        "decision": "route",
        "intent": {
            "document_type": "Business_License",
            "tag": "",
        },
    }


def test_skill_registry_reads_role_and_enabled_from_frontmatter_without_runtime_file(
    tmp_path: Path,
) -> None:
    _write_skill(tmp_path, "document-type-routing", "intent")
    _write_skill(tmp_path, "business-license-extraction", "business")
    _write_skill(tmp_path, "disabled-skill", "business", enabled=False)

    registry = SkillRegistry(tmp_path)

    assert registry.intent_skill_id == "document-type-routing"
    assert registry.enabled_business_skill_ids == ("business-license-extraction",)


def test_skill_registry_does_not_require_runtime_sidecars(tmp_path: Path) -> None:
    _write_skill(tmp_path, "document-type-routing", "intent")
    _write_skill(tmp_path, "business-license-extraction", "business")

    registry = SkillRegistry(tmp_path)

    assert registry.for_run("business-license-extraction")
