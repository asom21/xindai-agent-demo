import json
import re
from pathlib import Path

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.agents.fetch.router import FetchRouteTable
from app.agents.registry import AgentRegistry
from app.api.routes import create_api_router
from app.core.config import Settings
from app.core.services import AppServices
from app.main import create_app
from app.observability.tracing import TraceManager
from app.runtime.events import PUBLIC_EVENT_TYPES
from app.runtime.skills import SkillRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
DOC_PATHS = (
    PROJECT_ROOT / "README.md",
    PROJECT_ROOT / "docs" / "api.md",
    PROJECT_ROOT / "docs" / "model-adapter.md",
    PROJECT_ROOT / "docs" / "skills.md",
)


def _read_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _secret_violations(content: str) -> list[tuple[int, str]]:
    violations: list[tuple[int, str]] = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        env_assignment = re.fullmatch(
            r"[ \t]*(DEEPSEEK_API_KEY|LOGFIRE_TOKEN)[ \t]*=[ \t]*(.*)",
            line,
        )
        if env_assignment is not None and env_assignment.group(2).strip():
            violations.append((line_number, "non_empty_secret_env"))
        bearer = re.search(
            (
                r"(?i)\bAuthorization[ \t]*(?::|=)[ \t]*"
                r"[\"']?[ \t]*Bearer[ \t]+([^ \t\"'}]+)"
            ),
            line,
        )
        if bearer is not None:
            bearer_value = bearer.group(1)
            if bearer_value != "$env:DEEPSEEK_API_KEY" and len(bearer_value) >= 16:
                violations.append((line_number, "literal_bearer_token"))
        if any(
            pattern.search(line) is not None
            for pattern in (
                re.compile(r"(?i)\bsk-[a-z0-9_-]{16,}\b"),
                re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
                re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
                re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
            )
        ):
            violations.append((line_number, "common_secret_prefix"))
    return violations


def _markdown_section(content: str, heading: str) -> str:
    start = content.index(heading)
    end = content.find("\n## ", start + len(heading))
    return content[start:] if end == -1 else content[start:end]


def _first_json_block(content: str) -> object:
    match = re.search(r"```json\r?\n(.*?)\r?\n```", content, flags=re.DOTALL)
    assert match is not None, "missing JSON example block"
    return json.loads(match.group(1))


def _actual_skill_catalog() -> dict[str, object]:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    skill_registry = SkillRegistry(BACKEND_ROOT / "skills" / "fetch")
    services = AppServices(
        settings=settings,
        registry=AgentRegistry(startup_model=settings.deepseek_model),
        skill_registry=skill_registry,
        route_table=FetchRouteTable.load(BACKEND_ROOT / "config" / "fetch-routes.yml"),
        conversation_store=InMemoryConversationStore(),
        run_store=InMemoryRunStore(),
        trace_manager=TraceManager(None, None, enabled=False),
        model_runtime=None,
        pydantic_runtime=None,
        fetch_runner=None,
    )
    with TestClient(create_app(services=services)) as client:
        response = client.get("/api/agents/fetch/skills")
    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def _public_api_routes() -> set[tuple[str, str]]:
    routes: set[tuple[str, str]] = set()
    for route in create_api_router().routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods:
            if method in {"GET", "POST"}:
                routes.add((method, route.path))
    return routes


def _skill_ids() -> set[str]:
    skill_root = BACKEND_ROOT / "skills" / "fetch"
    return {
        child.name
        for child in skill_root.iterdir()
        if child.is_dir() and (child / "SKILL.md").is_file()
    }


def test_required_documentation_files_exist_and_are_utf8() -> None:
    for path in DOC_PATHS:
        assert path.is_file(), f"missing documentation file: {path.relative_to(PROJECT_ROOT)}"
        assert _read_utf8(path).strip(), (
            f"empty documentation file: {path.relative_to(PROJECT_ROOT)}"
        )


def test_documentation_contains_no_secret_like_values() -> None:
    contents = {path: _read_utf8(path) for path in DOC_PATHS}

    for path, content in contents.items():
        assert not _secret_violations(content), (
            f"secret-like value found in {path.relative_to(PROJECT_ROOT)}: "
            f"{_secret_violations(content)}"
        )

    assert "DEEPSEEK_API_KEY=" in contents[PROJECT_ROOT / "docs" / "model-adapter.md"]


def test_secret_detector_rejects_additional_sensitive_forms_without_echoing_values() -> None:
    synthetic_bearer = "Authorization: Bearer " + ("SYNTHETIC" * 3)
    synthetic_common_prefix = "gh" + "p_" + ("SYNTHETIC" * 3)
    synthetic_powershell_bearer = (
        'Authorization = "Bearer ' + ("SYNTHETIC" * 3) + '"'
    )
    content = "\n".join(
        (
            "LOGFIRE_TOKEN=" + ("SYNTHETIC" * 3),
            synthetic_bearer,
            synthetic_common_prefix,
            'Authorization: Bearer $env:DEEPSEEK_API_KEY',
            synthetic_powershell_bearer,
            'Authorization = "Bearer $env:DEEPSEEK_API_KEY"',
            "普通说明：Authorization 可以通过环境变量提供 Bearer 凭据。",
        )
    )

    violations = _secret_violations(content)
    categories = {category for _, category in violations}
    literal_bearer_lines = {
        line_number
        for line_number, category in violations
        if category == "literal_bearer_token"
    }

    assert categories == {
        "common_secret_prefix",
        "literal_bearer_token",
        "non_empty_secret_env",
    }
    assert literal_bearer_lines == {2, 5}


def test_api_document_lists_current_routes_and_public_events() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")

    assert _public_api_routes() == {
        ("GET", "/api/health"),
        ("GET", "/api/agents"),
        ("GET", "/api/agents/fetch/skills"),
        ("GET", "/api/examples/fetch/balance-sheet"),
        ("POST", "/api/agents/fetch/runs"),
        ("GET", "/api/runs/{run_id}"),
    }
    for method, path in _public_api_routes():
        assert method in content
        assert path in content
    for event_type in PUBLIC_EVENT_TYPES:
        assert event_type in content

    for token in (
        "id:",
        "event:",
        "data:",
        "thinking_level",
        "conversation_id",
        "document_payload",
        "model_not_configured",
        "run_not_found",
        "断线",
        "result_kind",
        "Usage",
        "Run",
        "模型请求数",
    ):
        assert token in content


def test_api_skill_catalog_example_matches_the_actual_read_only_endpoint() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")
    section = _markdown_section(content, "## GET /api/agents/fetch/skills")
    documented = _first_json_block(section)
    actual = _actual_skill_catalog()

    assert isinstance(documented, dict)
    documented_items = documented.get("items")
    actual_items = actual.get("items")
    assert isinstance(documented_items, list)
    assert isinstance(actual_items, list)
    assert len(documented_items) == len(actual_items)

    for documented_item, actual_item in zip(documented_items, actual_items, strict=True):
        assert isinstance(documented_item, dict)
        assert isinstance(actual_item, dict)
        for field in ("id", "description", "enabled", "role", "material_types"):
            assert documented_item.get(field) == actual_item.get(field)
        assert documented_item.get("content_hash") == "0" * 64


def test_readme_contains_runnable_commands_and_public_entry_points() -> None:
    content = _read_utf8(PROJECT_ROOT / "README.md")

    for command in (
        "uv sync --dev",
        "uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000",
        "uv run pytest -q",
        "uv run ruff check app tests",
        "uv run pyright app",
        "pnpm dev",
        "pnpm test",
        "pnpm lint",
        "pnpm typecheck",
        "pnpm build",
    ):
        assert command in content

    for entry_point in ("/", "/agents/fetch", "/runs/:runId", "/api/health"):
        assert entry_point in content

    for boundary in (
        "三个独立",
        "coming soon",
        "两次 `agent.run()`",
        "Skill/Tool 解耦",
        "PydanticAI 2.21.0",
        "PydanticAI Harness 0.14.0",
        "内存",
        "原始思维链",
    ):
        assert boundary in content


def test_model_document_matches_runtime_configuration_and_protocol_boundary() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "model-adapter.md")
    default_model = Settings.model_fields["deepseek_model"].default
    connection_section = _markdown_section(content, "## 连接检查")

    assert isinstance(default_model, str)
    for token in (
        str(default_model),
        "deepseek-v4-pro",
        "https://api.deepseek.com",
        "https://api.deepseek.com/anthropic",
        "OpenAIChatModel",
        "DeepSeekProvider",
        "AsyncOpenAI",
        "ModelSettings",
        "$env:DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "DEEPSEEK_MODEL",
        "RUN_REQUEST_LIMIT",
        "RUN_TOTAL_TOKEN_LIMIT",
        "RUN_OUTPUT_TOKEN_LIMIT",
    ):
        assert token in content

    for level in ("off", "low", "medium", "high"):
        assert level in content
    assert "不实现第二套 Anthropic adapter" in content
    assert "前端" in content and "不能" in content and "切换模型" in content
    assert "$env:DEEPSEEK_BASE_URL" in connection_section
    assert "$env:DEEPSEEK_API_KEY" in connection_section
    assert "TrimEnd" in connection_section
    assert "/models" in connection_section


def test_skill_document_tracks_current_catalog_and_loading_rules() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "skills.md")
    skill_ids = _skill_ids()

    assert skill_ids == {
        "document-type-routing",
        "balance-sheet-extraction",
        "cash-flow-statement-extraction",
        "income-statement-extraction",
        "account-statement-extraction",
        "other-material-handling",
    }
    for skill_id in skill_ids:
        assert skill_id in content

    for token in (
        "skill-01-info.md",
        "skill-02-Balance_Sheet.md",
        "skill-03-Cash_Flow_Statement.md",
        "skill-04-Income_Statement.md",
        "skill-06-other.md",
        "name:",
        "description:",
        "immediate-child",
        "include",
        "bundled scripts",
        "重启",
        "只读",
        "content_hash",
        "unsupported",
        "disabled",
        "ambiguous",
    ):
        assert token in content

    assert "静态 Skill→Tool 绑定表" in content
    for material_type in (
        "Balance_Sheet",
        "Cash_Flow_Statement",
        "Income_Statement",
        "Bank_Statement",
        "Alipay_Statement",
        "WeChatPay_Statement",
        "other",
    ):
        assert material_type in content
