from pathlib import Path

from fastapi.routing import APIRoute

from app.api.routes import create_api_router
from app.core.config import Settings
from app.runtime.events import PUBLIC_EVENT_TYPES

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
        assert "sk-" not in content.lower(), f"secret-like prefix found in {path.name}"
        for line in content.splitlines():
            if line.strip().startswith("DEEPSEEK_API_KEY="):
                assert line.strip() == "DEEPSEEK_API_KEY="

    assert "DEEPSEEK_API_KEY=" in contents[PROJECT_ROOT / "docs" / "model-adapter.md"]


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
