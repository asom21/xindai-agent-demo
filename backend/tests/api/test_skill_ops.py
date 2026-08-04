from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.core.services import AppServices
from app.main import create_app
from app.runtime.model import ModelRuntime
from app.runtime.skill_workspace import SkillWorkspace
from app.runtime.skills import SkillRegistry


def _ops_client(
    services_factory: Callable[..., AppServices],
    backend_root: Path,
    tmp_path: Path,
) -> tuple[TestClient, SkillWorkspace, AppServices]:
    workspace = SkillWorkspace(
        builtin_skill_root=backend_root / "skills" / "fetch",
        active_root=tmp_path / "agent-skills" / "fetch",
    )
    services = replace(services_factory(), skill_workspace=workspace)
    return TestClient(create_app(services=services)), workspace, services


def test_ops_skill_contract_contains_only_frontmatter_fields(
    services_factory: Callable[..., AppServices],
    backend_root: Path,
    tmp_path: Path,
) -> None:
    client, _, _ = _ops_client(services_factory, backend_root, tmp_path)

    catalog = client.get("/api/ops/fetch-skills").json()
    detail = client.get("/api/ops/fetch-skills/document-type-routing").json()

    assert catalog["intent_skill_id"] == "document-type-routing"
    assert len(catalog["items"]) == 13
    assert "business-license" in {item["id"] for item in catalog["items"]}
    assert set(detail) == {
        "id",
        "description",
        "content_hash",
        "builtin",
        "role",
        "enabled",
        "body",
    }
    assert detail["role"] == "intent"
    assert detail["enabled"] is True


def test_ops_create_save_delete_and_stale_hash(
    services_factory: Callable[..., AppServices],
    backend_root: Path,
    tmp_path: Path,
) -> None:
    client, _, _ = _ops_client(services_factory, backend_root, tmp_path)
    created = client.post(
        "/api/ops/fetch-skills",
        json={
            "skill_id": "business-license-extraction",
            "description": "处理Business_License营业执照",
            "body": "# 营业执照\n\n提取登记字段。",
            "enabled": False,
        },
    )
    assert created.status_code == 201
    first = created.json()
    payload = {
        "description": first["description"],
        "body": first["body"] + "\n补充规则。",
        "enabled": True,
        "expected_hash": first["content_hash"],
    }

    saved = client.post(
        "/api/ops/fetch-skills/business-license-extraction/save",
        json=payload,
    )
    conflict = client.post(
        "/api/ops/fetch-skills/business-license-extraction/save",
        json=payload,
    )
    deleted = client.post(
        "/api/ops/fetch-skills/business-license-extraction/delete",
        json={"expected_hash": saved.json()["content_hash"]},
    )

    assert saved.status_code == 200
    assert saved.json()["enabled"] is True
    assert conflict.status_code == 409
    assert deleted.status_code == 204


def test_ops_debug_uses_unsaved_frontmatter_snapshot(
    services_factory: Callable[..., AppServices],
    backend_root: Path,
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    import app.api.routes as routes_module

    client, workspace, services = _ops_client(services_factory, backend_root, tmp_path)
    services.model_runtime = cast(ModelRuntime, SimpleNamespace(model=object()))
    original = client.get("/api/ops/fetch-skills/id-card-extraction").json()
    captured: dict[str, object] = {}

    class FakeRuntime:
        def __init__(self, **kwargs: object) -> None:
            registry = cast(SkillRegistry, kwargs["skill_registry"])
            metadata = {item.id: item for item in registry.list_metadata()}
            captured["description"] = metadata["id-card-extraction"].description

    class FakeRunner:
        def __init__(self, **kwargs: object) -> None:
            captured["runner"] = kwargs

    async def fake_stream(*args: object, **kwargs: object):
        del args, kwargs
        yield ": keep-alive\n\n"

    monkeypatch.setattr(routes_module, "PydanticFetchRuntime", FakeRuntime)
    monkeypatch.setattr(routes_module, "FetchAgentRunner", FakeRunner)
    monkeypatch.setattr(routes_module, "stream_fetch_run", fake_stream)

    response = client.post(
        "/api/ops/fetch-debug/runs",
        json={
            "message": "身份证测试",
            "thinking_level": "low",
            "skill_override": {
                "skill_id": "id-card-extraction",
                "description": "草稿身份证提取",
                "body": original["body"] + "\n草稿规则",
                "enabled": True,
            },
        },
    )

    assert response.status_code == 200
    assert captured["description"] == "草稿身份证提取"
    assert not any(workspace.active_root.parent.glob(".fetch-skills-debug-*"))
