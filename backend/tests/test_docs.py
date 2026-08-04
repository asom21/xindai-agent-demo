import json
import re
from pathlib import Path
from typing import cast

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.agents.contracts import SkillCatalog
from app.agents.registry import AgentRegistry
from app.api.routes import create_api_router
from app.core.config import Settings
from app.core.services import AppServices
from app.main import create_app
from app.observability.tracing import TraceManager
from app.runtime.events import PUBLIC_EVENT_TYPES
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skills import SkillRegistry
from app.runtime.test_cases import TestCaseRegistry
from app.stores.memory import InMemoryConversationStore, InMemoryRunStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
DOC_PATHS = (
    PROJECT_ROOT / "README.md",
    PROJECT_ROOT / "docs" / "api.md",
    PROJECT_ROOT / "docs" / "model-adapter.md",
    PROJECT_ROOT / "docs" / "skills.md",
)
_SENSITIVE_ASSIGNMENT_PATTERNS = (
    re.compile(
        r"[ \t]*(?:DEEPSEEK_API_KEY|LOGFIRE_TOKEN)[ \t]*=[ \t]*(?P<value>.*)"
    ),
    re.compile(
        r"[ \t]*\$env:(?:DEEPSEEK_API_KEY|LOGFIRE_TOKEN)[ \t]*=[ \t]*"
        r"(?P<value>.*)"
    ),
    re.compile(
        r"[ \t]*export[ \t]+(?:DEEPSEEK_API_KEY|LOGFIRE_TOKEN)[ \t]*=[ \t]*"
        r"(?P<value>.*)"
    ),
    re.compile(
        r"[ \t]*(?P<quote>[\"']?)(?:DEEPSEEK_API_KEY|LOGFIRE_TOKEN)"
        r"(?P=quote)[ \t]*:[ \t]*(?P<value>.*)"
    ),
)
_SAME_LINE_BEARER_PATTERN = re.compile(
    r"(?i)\bAuthorization[ \t]*(?::|=)[ \t]*"
    r"[\"']?[ \t]*Bearer[ \t]+(?P<value>[^ \t\"'}]+)"
)
_AUTHORIZATION_ONLY_PATTERN = re.compile(
    r"(?i)[ \t]*(?P<key_quote>[\"']?)Authorization(?P=key_quote)"
    r"[ \t]*(?::|=)[ \t]*[\"']?[ \t]*"
)
_NEXT_LINE_BEARER_PATTERN = re.compile(
    r"(?i)[ \t]*(?P<quote>[\"']?)[ \t]*Bearer[ \t]+"
    r"(?P<value>[^ \t\"'}]+)(?P=quote)[ \t]*"
)
_COMMON_SECRET_PREFIX_PATTERNS = (
    re.compile(r"(?i)\bsk-[a-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)


def _read_utf8(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _unquote_assignment_value(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        return ""
    if stripped[0] in {"'", '"'}:
        quote = stripped[0]
        escaped = False
        closing_quote: int | None = None
        for index, character in enumerate(stripped[1:], start=1):
            if character == quote and not escaped:
                closing_quote = index
                break
            escaped = character == "\\" and not escaped
        if closing_quote is None:
            return stripped
        tail = stripped[closing_quote + 1 :]
        if re.fullmatch(r"[ \t]*,?[ \t]*(?:#.*)?", tail) is None:
            return stripped
        return stripped[1:closing_quote].strip()

    comment = re.search(r"(?:^|[ \t]+)#", stripped)
    if comment is not None:
        return stripped[: comment.start()].strip()
    return stripped


def _is_disallowed_bearer_value(value: str) -> bool:
    return value != "$env:DEEPSEEK_API_KEY" and len(value) >= 16


def _secret_violations(content: str) -> list[tuple[int, str]]:
    violations: list[tuple[int, str]] = []
    lines = content.splitlines()
    for line_index, line in enumerate(lines):
        line_number = line_index + 1
        for pattern in _SENSITIVE_ASSIGNMENT_PATTERNS:
            assignment = pattern.fullmatch(line)
            if assignment is None:
                continue
            if _unquote_assignment_value(assignment.group("value")):
                violations.append((line_number, "non_empty_secret_env"))
            break

        bearer = _SAME_LINE_BEARER_PATTERN.search(line)
        if bearer is not None:
            if _is_disallowed_bearer_value(bearer.group("value")):
                violations.append((line_number, "literal_bearer_token"))
        elif (
            _AUTHORIZATION_ONLY_PATTERN.fullmatch(line) is not None
            and line_index + 1 < len(lines)
        ):
            next_line_bearer = _NEXT_LINE_BEARER_PATTERN.fullmatch(lines[line_index + 1])
            if next_line_bearer is not None and _is_disallowed_bearer_value(
                next_line_bearer.group("value")
            ):
                violations.append((line_number + 1, "literal_bearer_token"))

        if any(pattern.search(line) is not None for pattern in _COMMON_SECRET_PREFIX_PATTERNS):
            violations.append((line_number, "common_secret_prefix"))
    return violations


def _markdown_section(content: str, heading: str) -> str:
    start = content.index(heading)
    end = content.find("\n## ", start + len(heading))
    return content[start:] if end == -1 else content[start:end]


def _first_json_block(content: str) -> object:
    match = re.search(r"```json\r?\n(.*?)\r?\n```", content, flags=re.DOTALL)
    assert match is not None, "missing JSON example block"
    return cast(object, json.loads(match.group(1)))


def _actual_skill_catalog() -> SkillCatalog:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    skill_registry = SkillRegistry(BACKEND_ROOT / "skills" / "fetch")
    services = AppServices(
        settings=settings,
        registry=AgentRegistry(startup_model=settings.deepseek_model),
        skill_registry=skill_registry,
        test_case_registry=TestCaseRegistry(
            PROJECT_ROOT / "examples" / "fetch-agent" / "test-cases"
        ),
        runtime_registry=SkillRuntimeRegistry(
            BACKEND_ROOT / "skills" / "fetch",
            skill_registry,
        ),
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
    return SkillCatalog.model_validate(cast(object, response.json()))


def _public_api_routes() -> set[tuple[str, str]]:
    routes: set[tuple[str, str]] = set()
    for route in create_api_router().routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods or set():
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


def test_secret_detector_covers_sensitive_assignments_and_bounded_bearer_lines() -> None:
    synthetic_value = "SYNTHETIC_VALUE_" + ("A" * 24)
    assignment_content = "\n".join(
        (
            f"DEEPSEEK_API_KEY={synthetic_value}",
            f"LOGFIRE_TOKEN='{synthetic_value}'",
            f'$env:DEEPSEEK_API_KEY = "{synthetic_value}"',
            f"$env:LOGFIRE_TOKEN = '{synthetic_value}'",
            f"export DEEPSEEK_API_KEY={synthetic_value}",
            f'export LOGFIRE_TOKEN="{synthetic_value}"',
            f'"DEEPSEEK_API_KEY": "{synthetic_value}"',
            f"'LOGFIRE_TOKEN': '{synthetic_value}'",
            f"DEEPSEEK_API_KEY: {synthetic_value}",
            f'LOGFIRE_TOKEN: "{synthetic_value}"',
        )
    )
    assignment_violations = _secret_violations(assignment_content)
    assignment_lines = {
        line_number
        for line_number, category in assignment_violations
        if category == "non_empty_secret_env"
    }

    assert assignment_lines == set(range(1, 11))
    assert synthetic_value not in repr(assignment_violations)

    empty_and_prose_content = "\n".join(
        (
            "DEEPSEEK_API_KEY=",
            '$env:LOGFIRE_TOKEN = ""',
            "export DEEPSEEK_API_KEY=''",
            '"LOGFIRE_TOKEN": ""',
            "DEEPSEEK_API_KEY:",
            "说明：DEEPSEEK_API_KEY 和 LOGFIRE_TOKEN 均由运行环境提供。",
        )
    )
    assert not _secret_violations(empty_and_prose_content)

    bearer_content = "\n".join(
        (
            "Authorization:",
            f"  Bearer {synthetic_value}",
            "Authorization =",
            f'  "Bearer {synthetic_value}"',
            "Authorization:",
            "  Bearer $env:DEEPSEEK_API_KEY",
            "Authorization =",
            '  "Bearer $env:DEEPSEEK_API_KEY"',
        )
    )
    bearer_violations = _secret_violations(bearer_content)
    bearer_lines = {
        line_number
        for line_number, category in bearer_violations
        if category == "literal_bearer_token"
    }

    assert bearer_lines == {2, 4}
    assert synthetic_value not in repr(bearer_violations)


def test_secret_detector_allows_empty_placeholders_with_safe_suffixes() -> None:
    empty_placeholders = "\n".join(
        (
            '"DEEPSEEK_API_KEY": "",',
            "'LOGFIRE_TOKEN': '', # optional",
            'LOGFIRE_TOKEN: "" # optional',
            "DEEPSEEK_API_KEY: '' # fill locally",
            "DEEPSEEK_API_KEY= # fill locally",
            "LOGFIRE_TOKEN=    # optional",
            'export DEEPSEEK_API_KEY="" # fill locally',
            "$env:LOGFIRE_TOKEN = '' # optional",
        )
    )

    assert not _secret_violations(empty_placeholders)

    synthetic_value = "SYNTHETIC_VALUE_" + ("B" * 24)
    non_empty_assignments = "\n".join(
        (
            f'"DEEPSEEK_API_KEY": "{synthetic_value}#inside",',
            f"LOGFIRE_TOKEN: '{synthetic_value}#inside' # optional",
            f"DEEPSEEK_API_KEY={synthetic_value} # fill locally",
            f'export LOGFIRE_TOKEN="{synthetic_value}" # optional',
        )
    )
    violations = _secret_violations(non_empty_assignments)
    violation_lines = {
        line_number
        for line_number, category in violations
        if category == "non_empty_secret_env"
    }

    assert violation_lines == {1, 2, 3, 4}
    assert synthetic_value not in repr(violations)


def test_secret_detector_supports_quoted_authorization_key_across_one_line() -> None:
    synthetic_value = "SYNTHETIC_BEARER_" + ("C" * 24)
    content = "\n".join(
        (
            '"Authorization":',
            f"  Bearer {synthetic_value}",
            '"Authorization":',
            "  Bearer $env:DEEPSEEK_API_KEY",
        )
    )

    violations = _secret_violations(content)
    bearer_lines = {
        line_number
        for line_number, category in violations
        if category == "literal_bearer_token"
    }

    assert bearer_lines == {2}
    assert synthetic_value not in repr(violations)


def test_api_document_lists_current_routes_and_public_events() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")

    assert _public_api_routes() == {
        ("GET", "/api/health"),
        ("GET", "/api/agents"),
        ("GET", "/api/agents/fetch/skills"),
        ("GET", "/api/agents/fetch/test-cases"),
        ("GET", "/api/agents/fetch/test-cases/{case_id}"),
        ("GET", "/api/ops/fetch-skills"),
        ("GET", "/api/ops/fetch-skills/{skill_id}"),
        ("POST", "/api/ops/fetch-skills"),
        ("POST", "/api/ops/fetch-skills/{skill_id}/save"),
        ("POST", "/api/ops/fetch-skills/{skill_id}/delete"),
        ("POST", "/api/ops/fetch-skills/{skill_id}/restore-builtin"),
        ("POST", "/api/ops/fetch-debug/runs"),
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
        "decision.completed",
        "完整 Run1 分类 JSON",
        "model_not_configured",
        "skill_config_invalid",
        "run_not_found",
        "断线",
        "result_format",
        "裸 JSON",
        "Usage",
        "Run",
        "模型请求数",
        '"warnings"',
        "model_output_truncated",
        "intent_output_truncated",
    ):
        assert token in content


def test_api_document_distinguishes_stage_and_whole_run_model_request_counts() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")
    event_section = _markdown_section(content, "## 公开事件合同")

    for token in (
        "model.request.completed.data.model_request_count",
        "当前阶段",
        "单次 `agent.run()`",
        "重新计数",
        "run.completed.data.model_request_count",
        "全运行总数",
        "run.completed.data.run_count",
        "实际 Run 数",
        "成功请求当前为 2 次",
        "Run1 失败时可能为 1 次",
        "RunUsage.requests",
    ):
        assert token in event_section


def test_api_document_distinguishes_stream_identity_from_queryable_trace_identity() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")
    event_section = _markdown_section(content, "## 公开事件合同")

    for token in (
        "data.trace_available",
        "event_id",
        "synthetic",
        "不可查询",
        "GET /api/runs/{run_id}",
        "run.started",
    ):
        assert token in event_section


def test_skill_document_describes_frontmatter_and_description_as_selection_sources() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "skills.md")
    selection_section = _markdown_section(content, "## Run2 动态选择")

    for token in (
        "Agent[None, str]",
        "当前启用的业务 Skill",
        "ID 和 description",
        "load_capability",
        "没有匹配 Skill",
        "加载多个业务 Skill",
        "原始字符串",
    ):
        assert token in selection_section
    for removed_contract in (
        "selected_skill_id",
        "output_mode",
        "output.snapshot",
    ):
        assert removed_contract not in content
    assert "runtime.yml" in content
    assert "一次性迁移" in content


def test_post_sse_example_omits_none_fields_and_explains_trace_nulls() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")
    post_section = _markdown_section(content, "## POST /api/agents/fetch/runs")

    assert '"error_message":null' not in post_section
    assert '"error_message": null' not in post_section
    for token in ("SSE", "省略", "None", "GET Trace", "null"):
        assert token in post_section


def test_api_skill_catalog_example_matches_the_actual_read_only_endpoint() -> None:
    content = _read_utf8(PROJECT_ROOT / "docs" / "api.md")
    section = _markdown_section(content, "## GET /api/agents/fetch/skills")
    documented = SkillCatalog.model_validate(_first_json_block(section))
    actual = _actual_skill_catalog()

    documented_items = documented.items
    actual_items = actual.items
    assert len(documented_items) == len(actual_items)

    for documented_item, actual_item in zip(documented_items, actual_items, strict=True):
        assert documented_item.id == actual_item.id
        assert documented_item.description == actual_item.description
        assert documented_item.enabled == actual_item.enabled
        assert documented_item.role == actual_item.role
        assert documented_item.content_hash == "0" * 64


def test_readme_contains_runnable_commands_and_public_entry_points() -> None:
    content = _read_utf8(PROJECT_ROOT / "README.md")

    for command in (
        "uv sync --dev",
        "uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000",
        "uv run pytest -q",
        "uv run ruff check app tests",
        "uv run pyright",
        "pnpm dev",
        "pnpm test",
        "pnpm lint",
        "pnpm typecheck",
        "pnpm build",
    ):
        assert command in content
    assert "uv run pyright app" not in content

    for entry_point in (
        "/",
        "/agents/fetch",
        "/ops/skills",
        "/runs/:runId",
        "/api/health",
    ):
        assert entry_point in content

    for boundary in (
        "三个独立",
        "coming soon",
        "成功请求固定执行 2 次 `agent.run()`",
        "Skill/Tool 解耦",
        "PydanticAI 2.21.0",
        "PydanticAI Harness 0.14.0",
        "请求级热更新",
        "Run1 JSON",
        "内存",
        "原始思维链",
    ):
        assert boundary in content


def test_readme_commands_start_at_repository_root_and_use_separate_terminals() -> None:
    content = _read_utf8(PROJECT_ROOT / "README.md")

    for token in ("所有命令块", "仓库根目录", "两个独立新终端"):
        assert token in content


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
        "FETCH_TOOL_RETRIES",
        "DEEPSEEK_HTTP_MAX_RETRIES",
        "Agent[None, str]",
        "标准 JSON 解析",
        "Tool Output",
        "response_format",
        "json_object",
        "finish_reason=length",
        "PromptedOutput",
    ):
        assert token in content

    for removed_contract in (
        "FETCH_INTENT_OUTPUT_RETRIES",
    ):
        assert removed_contract not in content

    for removed_limit in (
        "RUN_REQUEST_LIMIT",
        "RUN_TOTAL_TOKEN_LIMIT",
        "RUN_OUTPUT_TOKEN_LIMIT",
        "FETCH_MESSAGE_MAX_CHARS",
    ):
        assert removed_limit not in content

    for level in ("off", "low", "high"):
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
        "id-card-extraction",
        "other-material-handling",
        "business-license",
        "train-ticket-extraction",
        "taxi-invoice-extraction",
        "quota-invoice-extraction",
        "common-invoice-extraction",
        "value-added-invoice-extraction",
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
        "backend/agent-skills/fetch",
        "请求级热更新",
        "SkillWorkspace",
        "原子",
        "HTTP 409",
        "在线调试",
        "content_hash",
        "暂不支持",
        "停用",
        "ambiguous",
        "metadata:",
        "role: business",
        "enabled: true",
        "load_capability",
        "Agent[None, str]",
        "output.delta",
        '"document_type"',
        '"tag"',
        "裸 JSON",
        "不重试",
        "缺失的内置 ID",
        "common-invoice",
    ):
        assert token in content

    for removed_contract in (
        "direct_answer.completed",
        "RespondDecision",
        "reason_summary",
        '"tags"',
    ):
        assert removed_contract not in content

    assert "静态 Skill→Tool 绑定表" in content
    for material_type in (
        "Balance_Sheet",
        "Cash_Flow_Statement",
        "Income_Statement",
        "Bank_Statement",
        "Alipay_Statement",
        "WeChatPay_Statement",
        "ID_Card",
        "Business_License",
        "Valueadded_invoice",
        "Common_invoice",
        "Quota_invoice",
        "Taxi_invoice",
        "Train_ticket",
        "other",
    ):
        assert material_type in content
