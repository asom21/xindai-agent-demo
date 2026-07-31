# Xindai Agent Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个前后端分离的本地 Agent Demo，首页展示三个独立 Agent 入口，并完整实现基于 PydanticAI 两次 `agent.run()` 与 PydanticAI Harness Skills 的取数 Agent。

**Architecture:** FastAPI 后端在启动时创建并复用一个 DeepSeek 模型实例，分别执行意图识别 Run 与唯一业务 Skill Run；Python Router、Pydantic 输出模型、直接财务校验、内存 Store、SSE 事件和 Trace 共同组成取数链路。React/Vite 前端采用首页卡片、左侧 JSON 测试数据、右侧对话与可折叠执行反馈，并将业务结果与 Token、耗时和链路信息分区展示。

**Tech Stack:** Python 3.12/3.13、FastAPI、PydanticAI 2.21.0、PydanticAI Harness 0.14.0、DeepSeek OpenAI-compatible API、Logfire/OpenTelemetry（可选）、Pytest、React 19、TypeScript 5.9、Vite 7、React Router、Vitest、Testing Library、Framer Motion、Lucide。

---

## 实施约束

- 项目根目录固定为 `G:\idea\xindai-agent-demo`。
- 当前仓库没有远程，允许按任务做本地提交；每次开始执行前先运行 `git remote -v`，如果出现远程，按用户约定先询问是否提交，不得继续自动提交。
- 仓库本地 Git 作者保持 `tianjun`，提交信息统一使用 `Info: concise English summary` 形式。
- 真实 DeepSeek Key 不进入源码、文档、命令文本、测试快照或 Git；只从本地 `.env` 或进程环境变量读取。
- 取数 Agent 的两个 `agent.run()` 不抽象成所有 Agent 的统一流程；分析和报告只注册产品入口状态。
- 两次 `agent.run()` 不等于两次模型请求。Harness 的 deferred Skill 通常需要一次 `load_capability` 请求和一次结构化输出请求，因此链路页分别展示 Run 数与模型请求数。
- 不转发原始思维链。前端“思考反馈”只显示稳定阶段、Capability 加载、模型请求完成、校验和错误状态。
- 第一版不增加数据库、文件上传、OCR、鉴权、Docker、工作流引擎、规则引擎或 Skill 编辑能力。

## 文件地图

### 根目录

- Create `.gitignore`: 忽略 Python、Node、环境变量、测试缓存和 Logfire 本地状态。
- Create `README.md`: 项目总览、安装、启动、测试与页面入口。
- Create `examples/fetch-agent/balance-sheet-input.json`: 从 `skill-01-input.md` 清洗出的合法结构化测试数据。
- Create `docs/api.md`: HTTP、SSE、错误码和结果边界。
- Create `docs/model-adapter.md`: DeepSeek/OpenAI/Anthropic 地址、项目实际适配方式、Thinking 和密钥规则。
- Create `docs/skills.md`: Skill 标准、路由、迁移和只读边界。

### 后端

- Create `backend/pyproject.toml`: Python 依赖、测试、Ruff 和 Pyright 配置。
- Generate `backend/uv.lock`: 可复现依赖锁。
- Create `backend/.env.example`: 空 Key 和非敏感默认配置。
- Create `backend/app/main.py`: FastAPI 工厂、lifespan 与 CORS。
- Create `backend/app/api/routes.py`: 六个公开 API 与 SSE 连接生命周期。
- Create `backend/app/core/config.py`: Pydantic Settings 和环境解析。
- Create `backend/app/core/errors.py`: 稳定错误码与安全错误结构。
- Create `backend/app/core/services.py`: 应用服务容器，避免使用模块级可变单例。
- Create `backend/app/agents/contracts.py`: Agent 列表、统一运行请求和公开响应类型。
- Create `backend/app/agents/registry.py`: 三个独立 Agent 产品入口注册。
- Create `backend/app/agents/fetch/models.py`: 意图、提取结果、校验和运行请求 Pydantic 模型。
- Create `backend/app/agents/fetch/router.py`: YAML 路由加载、覆盖校验和路由决策。
- Create `backend/app/agents/fetch/validators.py`: 资产负债表、现金流量表、利润表和流水结构校验。
- Create `backend/app/agents/fetch/runner.py`: 只属于取数 Agent 的两次 Run 编排。
- Create `backend/app/runtime/model.py`: DeepSeek 模型实例、Thinking 映射和关闭逻辑。
- Create `backend/app/runtime/skills.py`: Harness `Skills` 快照、只读元数据和按 ID 选取。
- Create `backend/app/runtime/events.py`: PydanticAI 事件到稳定公开事件的转换。
- Create `backend/app/runtime/pydantic_runtime.py`: 取数所需 PydanticAI Agent 构建与执行。
- Create `backend/app/observability/tracing.py`: 内置 trace 标识、可选 Logfire 和 URL 模板。
- Create `backend/app/stores/memory.py`: 最小 ConversationStore、RunStore 接口和内存实现。
- Create `backend/config/fetch-routes.yml`: 材料类型、Skill、输出种类和校验器映射。
- Create `backend/skills/fetch/*/SKILL.md`: 六个标准 Harness Skill。
- Create `backend/tests/**`: 按模块放置后端测试和固定测试工厂。

### 前端

- Create `frontend/package.json`, `pnpm-lock.yaml`: 前端依赖与锁文件。
- Create `frontend/vite.config.ts`, `vitest.config.ts`, `tsconfig*.json`, `eslint.config.js`, `index.html`: React/Vite 基线。
- Create `frontend/src/main.tsx`, `frontend/src/app/App.tsx`, `frontend/src/app/routes.tsx`: 应用入口和三条页面路由。
- Create `frontend/src/api/http.ts`: API 基址、JSON 请求和错误解析。
- Create `frontend/src/pages/AgentHomePage.tsx`: 三个独立 Agent 卡片。
- Create `frontend/src/pages/FetchAgentPage.tsx`: 左侧数据与右侧对话主布局。
- Create `frontend/src/pages/RunTracePage.tsx`: 内置链路详情。
- Create `frontend/src/features/fetch-agent/types.ts`: SSE、结果、Skill 和 Trace 类型。
- Create `frontend/src/features/fetch-agent/services/fetchAgentApi.ts`: 取数 API 调用。
- Create `frontend/src/features/fetch-agent/services/streamProtocol.ts`: 增量 SSE 解析与稳定事件归并。
- Create `frontend/src/features/fetch-agent/hooks/useFetchRun.ts`: 运行、取消、消息、过程、结果和指标状态。
- Create `frontend/src/features/fetch-agent/components/*.tsx`: JSON 面板、Thinking、过程、结果、指标和 Skill 抽屉。
- Create `frontend/src/styles/*.css`: 全局 Token、首页、取数页和链路页样式。
- Create `frontend/src/**/*.test.ts(x)`: Vitest 与 Testing Library 测试。

### Task 1: 建立可复现的项目基线

**Files:**
- Create: `.gitignore`
- Create: `backend/pyproject.toml`
- Create: `backend/.env.example`
- Create: `backend/app/__init__.py`
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/core/__init__.py`
- Create: `backend/app/agents/__init__.py`
- Create: `backend/app/agents/fetch/__init__.py`
- Create: `backend/app/runtime/__init__.py`
- Create: `backend/app/observability/__init__.py`
- Create: `backend/app/stores/__init__.py`
- Create: `frontend/package.json`
- Create: `frontend/tsconfig.json`
- Create: `frontend/tsconfig.node.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/vitest.config.ts`
- Create: `frontend/eslint.config.js`
- Create: `frontend/index.html`
- Create: `frontend/src/vite-env.d.ts`
- Generate: `backend/uv.lock`
- Generate: `frontend/pnpm-lock.yaml`

- [ ] **Step 1: 复核 Git 与作者配置**

Run:

```powershell
git remote -v
git config user.name
git status --short --branch
```

Expected: 没有远程输出，作者为 `tianjun`，只有计划内文件变化。如果出现远程，在首次提交前停止并询问用户。

- [ ] **Step 2: 创建根忽略规则**

`.gitignore` 写入：

```gitignore
.idea/
.vscode/
.DS_Store

backend/.env
backend/.venv/
backend/.pytest_cache/
backend/.ruff_cache/
backend/.coverage
backend/htmlcov/
backend/**/__pycache__/
backend/**/*.py[cod]
backend/.logfire/

frontend/.env
frontend/node_modules/
frontend/dist/
frontend/coverage/
frontend/.vite/

*.log
```

- [ ] **Step 3: 创建后端依赖声明**

`backend/pyproject.toml` 写入：

```toml
[project]
name = "xindai-agent-demo-backend"
version = "0.1.0"
description = "PydanticAI and Harness based fetch-agent demo backend"
requires-python = ">=3.12,<3.14"
dependencies = [
    "fastapi>=0.116,<1",
    "logfire>=4.31,<5",
    "openai>=1.99,<2",
    "pydantic-ai-harness[skills]==0.14.0",
    "pydantic-ai-slim[logfire,openai]==2.21.0",
    "pydantic-settings>=2.10,<3",
    "pyyaml>=6.0.2,<7",
    "uvicorn[standard]>=0.35,<1",
]

[dependency-groups]
dev = [
    "httpx>=0.28,<1",
    "pyright>=1.1.408,<2",
    "pytest>=9,<10",
    "pytest-asyncio>=1.1,<2",
    "pytest-cov>=7,<8",
    "ruff>=0.14,<1",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
pythonpath = ["."]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]

[tool.pyright]
pythonVersion = "3.12"
typeCheckingMode = "strict"
include = ["app", "tests"]
```

同时创建上述八个空 `__init__.py`，只用于明确包边界，不放导入副作用。

- [ ] **Step 4: 创建无密钥示例配置**

`backend/.env.example` 写入：

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
LOGFIRE_TOKEN=
LOGFIRE_TRACE_URL_TEMPLATE=
CORS_ORIGINS=["http://localhost:5173"]
RUN_REQUEST_LIMIT=8
RUN_TOTAL_TOKEN_LIMIT=120000
RUN_OUTPUT_TOKEN_LIMIT=30000
```

- [ ] **Step 5: 创建前端依赖声明**

`frontend/package.json` 写入：

```json
{
  "name": "xindai-agent-demo-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "packageManager": "pnpm@10.17.1",
  "scripts": {
    "dev": "vite --host 0.0.0.0",
    "build": "tsc -b && vite build",
    "typecheck": "tsc -b",
    "lint": "eslint .",
    "test": "vitest",
    "test:run": "vitest run"
  },
  "dependencies": {
    "framer-motion": "^12.23.24",
    "lucide-react": "^0.552.0",
    "react": "^19.1.1",
    "react-dom": "^19.1.1",
    "react-router-dom": "^6.30.1"
  },
  "devDependencies": {
    "@eslint/js": "^10.0.1",
    "@testing-library/jest-dom": "^6.9.1",
    "@testing-library/react": "^16.3.0",
    "@testing-library/user-event": "^14.6.1",
    "@types/node": "^24.10.1",
    "@types/react": "^19.1.16",
    "@types/react-dom": "^19.1.9",
    "@vitejs/plugin-react": "^5.0.4",
    "eslint": "^10.4.0",
    "eslint-plugin-react-hooks": "^5.2.0",
    "eslint-plugin-react-refresh": "^0.4.24",
    "globals": "^17.6.0",
    "jsdom": "^27.0.1",
    "typescript": "^5.9.3",
    "typescript-eslint": "^8.60.0",
    "vite": "^7.1.12",
    "vitest": "^4.0.18"
  }
}
```

Vite 配置必须把 `/api` 代理到环境变量 `VITE_BACKEND_ORIGIN`，默认 `http://127.0.0.1:8000`；Vitest 使用 `jsdom` 和 `src/test/setup.ts`。

- [ ] **Step 6: 锁定依赖并验证版本**

Run:

```powershell
Set-Location G:\idea\xindai-agent-demo\backend
uv lock
uv sync --dev
uv run python -c "from importlib.metadata import version; print(version('pydantic-ai-slim')); print(version('pydantic-ai-harness'))"
Set-Location G:\idea\xindai-agent-demo\frontend
corepack pnpm install
```

Expected: Python 输出依次为 `2.21.0`、`0.14.0`；生成 `uv.lock` 和 `pnpm-lock.yaml`；命令不要求真实 API Key。

- [ ] **Step 7: 提交基线**

```powershell
git add .gitignore backend/pyproject.toml backend/uv.lock backend/.env.example backend/app frontend
git commit -m "Info: scaffold backend and frontend baselines"
```

### Task 2: 实现配置、DeepSeek 模型和动态 Thinking

**Files:**
- Create: `backend/app/core/config.py`
- Create: `backend/app/agents/fetch/models.py`
- Create: `backend/app/runtime/model.py`
- Create: `backend/tests/core/test_config.py`
- Create: `backend/tests/runtime/test_model.py`

- [ ] **Step 1: 写配置与模型失败测试**

`backend/tests/core/test_config.py` 覆盖：

```python
from app.core.config import Settings


def test_settings_start_without_model_key() -> None:
    settings = Settings(_env_file=None)
    assert settings.deepseek_api_key is None
    assert settings.deepseek_model == "deepseek-v4-flash"
    assert str(settings.deepseek_base_url).rstrip("/") == "https://api.deepseek.com"


def test_settings_parse_cors_and_limits() -> None:
    settings = Settings(
        _env_file=None,
        CORS_ORIGINS='["http://localhost:5173"]',
        RUN_REQUEST_LIMIT=6,
        RUN_TOTAL_TOKEN_LIMIT=9000,
        RUN_OUTPUT_TOKEN_LIMIT=2000,
    )
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.run_request_limit == 6
    assert settings.run_total_token_limit == 9000
    assert settings.run_output_token_limit == 2000
```

`backend/tests/runtime/test_model.py` 覆盖：

```python
from pydantic_ai.settings import ModelSettings
from pydantic import SecretStr

from app.core.config import Settings
from app.agents.fetch.models import ThinkingLevel
from app.runtime.model import (
    create_model_runtime,
    model_settings_for_thinking,
    resolve_effective_thinking,
)


def test_model_runtime_is_optional_without_key() -> None:
    assert create_model_runtime(Settings(_env_file=None)) is None


def test_model_runtime_uses_one_configured_deepseek_model() -> None:
    runtime = create_model_runtime(
        Settings(
            _env_file=None,
            DEEPSEEK_API_KEY=SecretStr("test-key"),
            DEEPSEEK_BASE_URL="https://example.invalid",
            DEEPSEEK_MODEL="deepseek-v4-flash",
        )
    )
    assert runtime is not None
    assert runtime.model.model_name == "deepseek-v4-flash"
    assert str(runtime.client.base_url).rstrip("/") == "https://example.invalid"


def test_thinking_level_maps_to_native_run_settings() -> None:
    assert model_settings_for_thinking(ThinkingLevel.OFF) == ModelSettings(thinking=False)
    assert model_settings_for_thinking(ThinkingLevel.LOW) == ModelSettings(thinking="low")
    assert model_settings_for_thinking(ThinkingLevel.MEDIUM) == ModelSettings(thinking="medium")
    assert model_settings_for_thinking(ThinkingLevel.HIGH) == ModelSettings(thinking="high")


def test_effective_thinking_reports_provider_behavior() -> None:
    assert resolve_effective_thinking(ThinkingLevel.OFF, True, True) == "provider_default"
    assert resolve_effective_thinking(ThinkingLevel.HIGH, False, False) is None
    assert resolve_effective_thinking(ThinkingLevel.LOW, True, False) == "low"
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
cd G:\idea\xindai-agent-demo\backend
uv run pytest tests/core/test_config.py tests/runtime/test_model.py -q
```

Expected: 因 `app.core.config` 和 `app.runtime.model` 不存在而失败。

- [ ] **Step 3: 实现 Settings**

`backend/app/core/config.py` 定义 `Settings(BaseSettings)`，字段名使用 snake_case，环境变量通过 `validation_alias` 接入；Key 使用 `SecretStr | None`；所有限制必须为正数；`cors_origins` 是列表；`model_config` 使用 `SettingsConfigDict(env_file='.env', extra='ignore', case_sensitive=False)`。

核心字段：

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    deepseek_api_key: SecretStr | None = Field(default=None, validation_alias="DEEPSEEK_API_KEY")
    deepseek_base_url: AnyHttpUrl = Field(
        default="https://api.deepseek.com", validation_alias="DEEPSEEK_BASE_URL"
    )
    deepseek_model: str = Field(default="deepseek-v4-flash", validation_alias="DEEPSEEK_MODEL")
    logfire_token: SecretStr | None = Field(default=None, validation_alias="LOGFIRE_TOKEN")
    logfire_trace_url_template: str | None = Field(
        default=None, validation_alias="LOGFIRE_TRACE_URL_TEMPLATE"
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173"], validation_alias="CORS_ORIGINS"
    )
    run_request_limit: PositiveInt = Field(default=8, validation_alias="RUN_REQUEST_LIMIT")
    run_total_token_limit: PositiveInt = Field(
        default=120_000, validation_alias="RUN_TOTAL_TOKEN_LIMIT"
    )
    run_output_token_limit: PositiveInt = Field(
        default=30_000, validation_alias="RUN_OUTPUT_TOKEN_LIMIT"
    )
```

同时在 `backend/app/agents/fetch/models.py` 先定义供请求和 Runtime 共用的 `ThinkingLevel(StrEnum)`，四个值为 `off`、`low`、`medium`、`high`；后续任务只扩展同一文件，不重复定义枚举。

- [ ] **Step 4: 实现单模型 Runtime 与 Thinking 映射**

`backend/app/runtime/model.py` 必须：

```python
@dataclass(slots=True)
class ModelRuntime:
    model: OpenAIChatModel
    client: AsyncOpenAI
    model_name: str
    supports_thinking: bool
    thinking_always_enabled: bool

    async def close(self) -> None:
        await self.client.close()


def create_model_runtime(settings: Settings) -> ModelRuntime | None:
    if settings.deepseek_api_key is None:
        return None
    client = AsyncOpenAI(
        api_key=settings.deepseek_api_key.get_secret_value(),
        base_url=str(settings.deepseek_base_url),
    )
    provider = DeepSeekProvider(openai_client=client)
    profile = provider.model_profile(settings.deepseek_model)
    return ModelRuntime(
        model=OpenAIChatModel(settings.deepseek_model, provider=provider),
        client=client,
        model_name=settings.deepseek_model,
        supports_thinking=bool(profile and profile.supports_thinking),
        thinking_always_enabled=bool(profile and profile.thinking_always_enabled),
    )


def model_settings_for_thinking(level: ThinkingLevel) -> ModelSettings:
    effort_by_level: dict[ThinkingLevel, bool | Literal["low", "medium", "high"]] = {
        ThinkingLevel.OFF: False,
        ThinkingLevel.LOW: "low",
        ThinkingLevel.MEDIUM: "medium",
        ThinkingLevel.HIGH: "high",
    }
    return ModelSettings(thinking=effort_by_level[level])
```

另提供纯函数 `resolve_effective_thinking(level, supports_thinking, thinking_always_enabled)`：不支持 Thinking 时返回 `None`；provider 强制思考且请求 off 时返回 `provider_default`；其他情况返回请求档位。`ModelRuntime.effective_thinking(level)` 调用该函数。不得为四个 Thinking 档位创建四个模型，也不得把 API Key 放进 repr、异常或日志。

- [ ] **Step 5: 运行测试与静态检查**

Run:

```powershell
uv run pytest tests/core/test_config.py tests/runtime/test_model.py -q
uv run ruff check app/core/config.py app/runtime/model.py tests/core tests/runtime
uv run pyright app/core/config.py app/runtime/model.py
```

Expected: 测试全部通过，Ruff 和 Pyright 无错误。

- [ ] **Step 6: 提交模型适配**

```powershell
git add backend/app/core/config.py backend/app/agents/fetch/models.py backend/app/runtime/model.py backend/tests/core backend/tests/runtime
git commit -m "Info: add DeepSeek model and thinking settings"
```

### Task 3: 标准化六个 Skill 并建立 Harness 只读快照

**Files:**
- Create: `backend/skills/fetch/document-type-routing/SKILL.md`
- Create: `backend/skills/fetch/balance-sheet-extraction/SKILL.md`
- Create: `backend/skills/fetch/cash-flow-statement-extraction/SKILL.md`
- Create: `backend/skills/fetch/income-statement-extraction/SKILL.md`
- Create: `backend/skills/fetch/account-statement-extraction/SKILL.md`
- Create: `backend/skills/fetch/other-material-handling/SKILL.md`
- Create: `backend/app/runtime/skills.py`
- Create: `backend/tests/runtime/test_skills.py`

- [ ] **Step 1: 写 Skill 快照失败测试**

```python
from pathlib import Path

import pytest
from pydantic_ai_harness.skills import Skills

from app.runtime.skills import SkillRegistry


EXPECTED_SKILLS = {
    "document-type-routing",
    "balance-sheet-extraction",
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "other-material-handling",
}


def test_harness_scans_all_standard_skills(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)
    assert {item.id for item in registry.list_metadata()} == EXPECTED_SKILLS
    assert all(len(item.content_hash) == 64 for item in registry.list_metadata())


def test_registry_returns_single_skill_capability(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)
    capability = registry.for_run("balance-sheet-extraction")
    assert isinstance(capability, Skills)
    assert capability.include == frozenset({"balance-sheet-extraction"})


def test_unknown_skill_is_rejected(skill_root: Path) -> None:
    registry = SkillRegistry(skill_root)
    with pytest.raises(KeyError, match="missing-skill"):
        registry.for_run("missing-skill")
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/runtime/test_skills.py -q
```

Expected: 因 Skill 目录和 `SkillRegistry` 不存在而失败。

- [ ] **Step 3: 迁移意图 Skill**

`document-type-routing/SKILL.md` 从 `G:\idea\ths-ai-prd\skill\skill\skill-01-info.md` 迁移，frontmatter 固定为：

```markdown
---
name: document-type-routing
description: 识别结构化文档的主材料类型；综合授信或尽调材料归为 other，并为 other 返回受控信息标签。
---
```

正文必须保留原文件全部 14 个材料类型、综合材料优先归 `other` 的判断、五类 tag 和非 `other` 时 tag 为空的约束；删除提示模型“只输出 JSON 文本”的要求，改为“输出必须符合 `IntentResult` Pydantic 类型”；增加 `confidence` 为 `0..1`；禁止输出 Skill 路径、Tool ID 或未定义材料类型。

- [ ] **Step 4: 迁移三份财务 Skill**

三份财务 Skill 分别读取原文件：

- `skill-02-Balance_Sheet.md` -> `balance-sheet-extraction`
- `skill-03-Cash_Flow_Statement.md` -> `cash-flow-statement-extraction`
- `skill-04-Income_Statement.md` -> `income-statement-extraction`

每个文件必须执行以下完整转换：

1. 添加与目录同名的 `name` 和不超过 1,024 字符的 `description`。
2. 保留原始科目表、固定行次、唯一英文 Key、同义词、置信度、bbox、多年度和全层级勾稽流程，不得删减科目或公式。
3. 允许原始文档中出现科目表之外的新准则行；按原顺序追加为额外字段，不丢弃。
4. 删除大段伪 JSON 模板、JSON 注释、`0-100`、`|| null`、中文逗号、省略号和压成一行的要求。
5. 输出改为 `FinancialStatementResult`：`document_type`、`report_info`、`periods[].fields[]`、`confidence_score`、`error_message`；`validation` 留空，由 Python 覆盖。
6. `fields` 每项固定为 `field_id`、`label`、`row_no`、`section`、`calculation_role`、`sign`、`value`、`confidence`、`bbox`，金额不得格式化成带逗号字符串；新准则额外行也必须归入正确 section，避免 Python 写死所有新科目。
7. 对空白金额使用 `null`，不使用空字符串或虚构 `0`；标题行允许 `value=null`。
8. 删除原文件中“截止日期 2023 年则 report_year 为 2024 年”的错误加一规则；`report_year` 必须来自列标题或报告日期的真实年份，例如 `2023-12-31` 对应 `2023`。

- [ ] **Step 5: 迁移流水与 other Skill**

`account-statement-extraction/SKILL.md` 从流水原文件迁移，保留全量逐行、原始列顺序、禁止统计分析和三种流水共用的规则；把“读取图片”改为“读取传入的结构化 OCR/文档 block”；把 Markdown 表格输出改为 `AccountStatementResult` 的 `metadata[]`、`columns[]`、`transactions[].cells[]`，每个 cell 含置信度和 bbox。

`other-material-handling/SKILL.md` 不保留原来单行文案，改为：只处理 Run 1 已判定 `other` 的综合或无法归类材料；输出 `OtherMaterialResult`，包含受控 tags、简短摘要和按原文提取的 sections；不得把已识别但没有业务 Skill 的发票、证照或票据偷偷降级为 other。

- [ ] **Step 6: 实现只读 SkillRegistry**

`SkillRegistry` 在构造时：

- 使用 `Skills(skill_root)` 验证并形成全量 Harness 快照。
- 通过公开 `AbstractCapability.apply(visitor)` 收集 `Capability.id` 与 `description`，不导入 Harness 私有 loader。
- 对每个 `SKILL.md` 计算 SHA-256。
- 为每个 ID 预建 `Skills(skill_root, include=[skill_id])`，Run 时只返回单 Skill Capability。
- 不提供刷新、编辑、删除、启停或脚本执行方法。

公开模型：

```python
class SkillMetadata(BaseModel):
    id: str
    description: str
    enabled: Literal[True] = True
    content_hash: str
```

- [ ] **Step 7: 验证所有 Skill**

Run:

```powershell
uv run pytest tests/runtime/test_skills.py -q
uv run python -c "from pathlib import Path; from app.runtime.skills import SkillRegistry; print([x.id for x in SkillRegistry(Path('skills/fetch')).list_metadata()])"
```

Expected: 六个稳定 ID 按目录名加载；没有 Harness frontmatter 警告；列表不包含原始 `skill-01-input`。

- [ ] **Step 8: 提交 Skill 标准化**

```powershell
git add backend/skills backend/app/runtime/skills.py backend/tests/runtime/test_skills.py
git commit -m "Info: standardize fetch agent skills"
```

### Task 4: 清洗测试数据并建立可验证路由配置

**Files:**
- Create: `examples/fetch-agent/balance-sheet-input.json`
- Create: `backend/config/fetch-routes.yml`
- Create: `backend/app/agents/fetch/models.py`
- Create: `backend/app/agents/fetch/router.py`
- Create: `backend/tests/agents/fetch/test_router.py`
- Create: `backend/tests/test_examples.py`

- [ ] **Step 1: 写路由和示例失败测试**

```python
import json
from pathlib import Path

import pytest

from app.agents.fetch.models import MaterialType
from app.agents.fetch.router import FetchRouteTable, UnsupportedMaterialTypeError


def test_balance_sheet_example_is_valid_json(project_root: Path) -> None:
    payload = json.loads(
        (project_root / "examples/fetch-agent/balance-sheet-input.json").read_text(encoding="utf-8")
    )
    assert isinstance(payload, list)
    assert any(block.get("type") == "table" for block in payload)


def test_three_account_types_share_one_skill(route_table: FetchRouteTable) -> None:
    skill_ids = {
        route_table.select(material_type).skill_id
        for material_type in (
            MaterialType.BANK_STATEMENT,
            MaterialType.ALIPAY_STATEMENT,
            MaterialType.WECHAT_PAY_STATEMENT,
        )
    }
    assert skill_ids == {"account-statement-extraction"}


def test_known_but_unconfigured_type_stops_after_intent(route_table: FetchRouteTable) -> None:
    with pytest.raises(UnsupportedMaterialTypeError, match="Valueadded_invoice"):
        route_table.select(MaterialType.VALUE_ADDED_INVOICE)


def test_route_config_covers_every_material_type_once(route_table: FetchRouteTable) -> None:
    assert route_table.covered_types == set(MaterialType)
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/agents/fetch/test_router.py tests/test_examples.py -q
```

Expected: 因示例、配置、类型和 Router 不存在而失败。

- [ ] **Step 3: 创建路由所需基础枚举**

在已有 `ThinkingLevel` 的同一文件中增加完整 `MaterialType` 和 `OtherTag`：

```python
class MaterialType(StrEnum):
    VALUE_ADDED_INVOICE = "Valueadded_invoice"
    COMMON_INVOICE = "Common_invoice"
    QUOTA_INVOICE = "Quota_invoice"
    TAXI_INVOICE = "Taxi_invoice"
    TRAIN_TICKET = "Train_ticket"
    ID_CARD = "ID_Card"
    BUSINESS_LICENSE = "Business_License"
    BALANCE_SHEET = "Balance_Sheet"
    CASH_FLOW_STATEMENT = "Cash_Flow_Statement"
    INCOME_STATEMENT = "Income_Statement"
    BANK_STATEMENT = "Bank_Statement"
    ALIPAY_STATEMENT = "Alipay_Statement"
    WECHAT_PAY_STATEMENT = "WeChatPay_Statement"
    OTHER = "other"


class OtherTag(StrEnum):
    SUBJECT_AND_EQUITY = "主体与股权信息"
    GOVERNANCE_AND_PERSONNEL = "治理与人员信息"
    OPERATIONS_AND_PRODUCTS = "经营与产品信息"
    COOPERATION_AND_CREDIT = "合作与资信信息"
    FINANCIAL_INFORMATION = "财务信息"
```

`OtherTag` 必须只包含原意图 Skill 的五个中文 tag；不得再次声明 `ThinkingLevel`。

- [ ] **Step 4: 清洗 skill-01-input 为纯 JSON**

从 `G:\idea\ths-ai-prd\skill\skill\skill-01-input.md` 只提取 fenced block 中的结构化数组，解除 `\n` 和 `\"` 转义，删除 `inputjson`、自然语言命令、代码围栏和 `img_path` 中与本地不存在图片的耦合；保留所有 text/table block、caption、footnote、table HTML、bbox 和 page_idx。写入 `examples/fetch-agent/balance-sheet-input.json` 后必须通过 `json.loads`，且不得改变表格正文中的财务数字。

- [ ] **Step 5: 创建集中路由配置**

`backend/config/fetch-routes.yml` 写入：

```yaml
intent_skill: document-type-routing
routes:
  Balance_Sheet:
    skill_id: balance-sheet-extraction
    output_kind: financial_statement
    validator: balance_sheet
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
  Income_Statement:
    skill_id: income-statement-extraction
    output_kind: financial_statement
    validator: income_statement
  Bank_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  Alipay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  WeChatPay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  other:
    skill_id: other-material-handling
    output_kind: other_material
    validator: other_material
unsupported_types:
  - Valueadded_invoice
  - Common_invoice
  - Quota_invoice
  - Taxi_invoice
  - Train_ticket
  - ID_Card
  - Business_License
```

- [ ] **Step 6: 实现强校验 Router**

`FetchRouteTable.load(path)` 用 Pydantic 校验 YAML，启动时必须拒绝：重复类型、未知类型、route 与 unsupported 重叠、任何 `MaterialType` 未覆盖、未知 `output_kind` 或未知 `validator`。`select()` 对 unsupported 抛出包含材料类型的 `UnsupportedMaterialTypeError`，不能返回 other。

- [ ] **Step 7: 运行测试与配置检查**

Run:

```powershell
uv run pytest tests/agents/fetch/test_router.py tests/test_examples.py -q
uv run python -m json.tool ..\examples\fetch-agent\balance-sheet-input.json > $null
```

Expected: 测试通过，JSON 格式校验退出码为 0。

- [ ] **Step 8: 提交路由和示例**

```powershell
git add examples backend/config backend/app/agents/fetch/models.py backend/app/agents/fetch/router.py backend/tests/agents/fetch/test_router.py backend/tests/test_examples.py
git commit -m "Info: add fetch routing and example payload"
```

### Task 5: 定义取数输入、意图和三类业务输出

**Files:**
- Modify: `backend/app/agents/fetch/models.py`
- Create: `backend/tests/agents/fetch/test_models.py`

- [ ] **Step 1: 写 Pydantic 模型失败测试**

测试必须覆盖：

```python
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.agents.fetch.models import (
    AccountStatementResult,
    AmountField,
    FetchRunRequest,
    FinancialStatementResult,
    IntentResult,
    MaterialType,
    StatementPeriod,
)


def test_intent_tags_are_only_allowed_for_other() -> None:
    with pytest.raises(ValidationError, match="tags"):
        IntentResult(
            document_type=MaterialType.BALANCE_SHEET,
            tags=["财务信息"],
            confidence=0.9,
        )


def test_statement_period_rejects_duplicate_field_ids() -> None:
    field = AmountField(
        field_id="Total_Assets",
        label="资产合计",
        row_no="0038",
        section="balance_sheet_reconciliation",
        calculation_role="total",
        value=Decimal("100.00"),
        confidence=99,
        bbox=[0, 0, 10, 10],
    )
    with pytest.raises(ValidationError, match="duplicate field_id"):
        StatementPeriod(report_year="2023", report_date="2023-12-31", fields=[field, field])


def test_fetch_request_accepts_object_or_array_but_not_scalar() -> None:
    assert FetchRunRequest(message="提取", document_payload=[]).document_payload == []
    assert FetchRunRequest(message="提取", document_payload={}).document_payload == {}
    with pytest.raises(ValidationError):
        FetchRunRequest(message="提取", document_payload="raw text")


def test_business_results_have_no_platform_metadata() -> None:
    forbidden = {"run_id", "trace_url", "logfire_url", "token_usage", "duration_ms"}
    assert forbidden.isdisjoint(FinancialStatementResult.model_fields)
    assert forbidden.isdisjoint(AccountStatementResult.model_fields)
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/agents/fetch/test_models.py -q
```

Expected: 新类型尚未定义导致失败。

- [ ] **Step 3: 定义请求与意图类型**

`FetchRunRequest` 字段：

```python
DocumentPayload = dict[str, JsonValue] | list[JsonValue]


class FetchRunRequest(BaseModel):
    conversation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=4_000)
    document_payload: DocumentPayload
    thinking_level: ThinkingLevel = ThinkingLevel.MEDIUM


class IntentResult(BaseModel):
    document_type: MaterialType
    tags: list[OtherTag] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    reason_summary: str = Field(min_length=1, max_length=300)
```

`IntentResult` 用 `model_validator` 保证非 `other` 时 tags 为空；`reason_summary` 是可公开的简短分类依据，不允许包含原始思维链。

- [ ] **Step 4: 定义通用来源字段和财务报表结果**

完整类型：

```python
class BoundingBox(RootModel[tuple[float, float, float, float]]):
    @model_validator(mode="after")
    def validate_order(self) -> Self:
        x1, y1, x2, y2 = self.root
        if x2 < x1 or y2 < y1:
            raise ValueError("bbox coordinates must be ordered")
        return self


class SourceField(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    value: str | None = None
    confidence: int = Field(ge=0, le=100)
    bbox: BoundingBox | None = None


class AmountField(BaseModel):
    field_id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    label: str = Field(min_length=1, max_length=200)
    row_no: str = Field(pattern=r"^(|[0-9]{4,})$")
    section: Literal[
        "current_assets",
        "noncurrent_assets",
        "current_liabilities",
        "noncurrent_liabilities",
        "equity",
        "balance_sheet_reconciliation",
        "operating_cash_flow",
        "investing_cash_flow",
        "financing_cash_flow",
        "cash_reconciliation",
        "income_statement",
        "other",
    ]
    calculation_role: Literal["header", "component", "subtotal", "total", "memo"]
    sign: Literal[-1, 1] = 1
    value: Decimal | None = None
    confidence: int = Field(ge=0, le=100)
    bbox: BoundingBox | None = None


class StatementPeriod(BaseModel):
    report_year: str = Field(pattern=r"^[0-9]{4}$")
    report_date: str | None = None
    fields: list[AmountField]


class FinancialStatementResult(BaseModel):
    result_kind: Literal["financial_statement"] = "financial_statement"
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[
        MaterialType.BALANCE_SHEET,
        MaterialType.CASH_FLOW_STATEMENT,
        MaterialType.INCOME_STATEMENT,
    ]
    report_info: list[SourceField]
    periods: list[StatementPeriod] = Field(min_length=1)
    confidence_score: int = Field(ge=0, le=100)
    validation: ValidationSummary | None = None
    error_message: str | None = None
```

`StatementPeriod` 拒绝重复 `field_id`。`validation` 允许模型阶段为空，但 Runner 返回前必须由 Python 覆盖。

- [ ] **Step 5: 定义流水和 other 结果**

```python
class TransactionRow(BaseModel):
    row_index: PositiveInt
    cells: list[SourceField] = Field(min_length=1)


class AccountStatementResult(BaseModel):
    result_kind: Literal["account_statement"] = "account_statement"
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[
        MaterialType.BANK_STATEMENT,
        MaterialType.ALIPAY_STATEMENT,
        MaterialType.WECHAT_PAY_STATEMENT,
    ]
    metadata: list[SourceField]
    columns: list[str] = Field(min_length=1)
    transactions: list[TransactionRow]
    confidence_score: int = Field(ge=0, le=100)
    validation: ValidationSummary | None = None
    error_message: str | None = None


class ExtractedSection(BaseModel):
    title: str
    content: str
    confidence: int = Field(ge=0, le=100)
    page_indexes: list[int] = Field(default_factory=list)


class OtherMaterialResult(BaseModel):
    result_kind: Literal["other_material"] = "other_material"
    status: Literal["success", "validation_warning"] = "success"
    document_type: Literal[MaterialType.OTHER] = MaterialType.OTHER
    tags: list[OtherTag]
    summary: str
    sections: list[ExtractedSection]
    validation: ValidationSummary | None = None
    error_message: str | None = None


FetchBusinessResult = Annotated[
    FinancialStatementResult | AccountStatementResult | OtherMaterialResult,
    Field(discriminator="result_kind"),
]
```

`ValidationCheck` 和 `ValidationSummary` 同文件定义，状态只允许 `passed|failed|skipped` 与 `passed|failed|partial`，金额使用 `Decimal | None`，并包含缺失字段列表。

- [ ] **Step 6: 运行测试和 schema 快照检查**

Run:

```powershell
uv run pytest tests/agents/fetch/test_models.py -q
uv run python -c "from app.agents.fetch.models import FetchBusinessResult; from pydantic import TypeAdapter; print(sorted(TypeAdapter(FetchBusinessResult).json_schema()['$defs']))"
```

Expected: 测试通过；schema 中出现三类结果定义；业务结果模型没有平台元数据字段。

- [ ] **Step 7: 提交输出模型**

```powershell
git add backend/app/agents/fetch/models.py backend/tests/agents/fetch/test_models.py
git commit -m "Info: add typed fetch agent contracts"
```

### Task 6: 实现完整财务勾稽与结构校验

**Files:**
- Create: `backend/app/agents/fetch/validators.py`
- Create: `backend/tests/agents/fetch/test_validators.py`

- [ ] **Step 1: 写 22 条公式与结构校验失败测试**

测试工厂构造包含全部关键字段的三个 period，并断言：

```python
def test_balance_sheet_runs_eight_checks(balanced_balance_sheet_result):
    validated = validate_balance_sheet(balanced_balance_sheet_result)
    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 8


def test_cash_flow_runs_ten_checks(balanced_cash_flow_result):
    validated = validate_cash_flow_statement(balanced_cash_flow_result)
    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 10


def test_income_statement_runs_four_checks(balanced_income_result):
    validated = validate_income_statement(balanced_income_result)
    assert validated.validation is not None
    assert validated.validation.status == "passed"
    assert len(validated.validation.checks) == 4


def test_difference_over_ten_cents_keeps_data_and_marks_warning(balanced_balance_sheet_result):
    broken = replace_amount(balanced_balance_sheet_result, "Total_Assets", "100.11")
    validated = validate_balance_sheet(broken)
    assert validated.status == "validation_warning"
    assert validated.validation.status == "failed"
    assert any(check.difference == Decimal("0.11") for check in validated.validation.checks)


def test_missing_operand_is_skipped_not_treated_as_zero(balanced_income_result):
    result = remove_amount(balanced_income_result, "Investment_Income")
    validated = validate_income_statement(result)
    assert validated.validation.status == "partial"
    assert any(check.status == "skipped" for check in validated.validation.checks)


def test_inventory_net_value_is_not_double_counted(balance_sheet_with_gross_reserve_and_net):
    validated = validate_balance_sheet(balance_sheet_with_gross_reserve_and_net)
    assert validated.validation.status == "passed"


def test_new_standard_component_participates_by_section(balance_sheet_with_contract_assets):
    validated = validate_balance_sheet(balance_sheet_with_contract_assets)
    assert validated.validation.status == "passed"
```

流水测试必须验证列名唯一、row_index 唯一、每行 cell 名属于 columns；other 测试验证 tags 与 Run 1 tags 一致。

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/agents/fetch/test_validators.py -q
```

Expected: 校验函数不存在导致失败。

- [ ] **Step 3: 实现统一检查构造器**

`validators.py` 定义 `TOLERANCE = Decimal('0.10')`、按 `field_id` 建索引、缺失字段返回 skipped、Decimal 绝对差比较和 `apply_validation(result, checks)`；任何校验都不得修改提取金额，只通过 `model_copy(update=...)` 写入 `validation` 与业务 `status`。

- [ ] **Step 4: 实现资产负债表 8 条检查**

按每个 period 执行：

1. `Total_Current_Assets` = `section=current_assets` 且 `calculation_role=component` 的分项按 sign 加总；库存优先使用 `Net_Inventory`，否则 `Inventory - Inventory_Depreciation_Reserve`，不能同时计入 gross 与 net。
2. `Total_Noncurrent_Assets` = `section=noncurrent_assets` 且 `calculation_role=component` 的分项按 sign 加总；固定资产优先使用 `Net_Fixed_Assets`，否则 `Original_Fixed_Assets - Accumulated_Depreciation`。
3. `Total_Assets = Total_Current_Assets + Total_Noncurrent_Assets`。
4. `Total_Current_Liabilities` = `section=current_liabilities` 且 `calculation_role=component` 的负债分项按 sign 加总。
5. `Total_Noncurrent_Liabilities` = `section=noncurrent_liabilities` 且 `calculation_role=component` 的分项按 sign 加总；`Total_Long_Liabilities` 是 subtotal，不与其下属 component 重复相加。
6. `Total_Liabilities = Total_Current_Liabilities + Total_Noncurrent_Liabilities`。
7. `Total_Equity` = `section=equity` 且 `calculation_role=component` 的权益项按 sign 加总；`Treasury_Stock.sign=-1`，其余常规权益项为 1。
8. `Total_Assets = Total_Liabilities + Total_Equity`。若存在 `Total_Liability_Equity`，同一检查还比较它与右侧合计；该检查的 `difference` 取两项差额绝对值的较大者，任一超过 0.10 元即 failed，因此检查总数仍固定为 8。

新准则额外行保留在输出中，并通过 section/role/sign 参与正确层级；role 为 subtotal、total、header 或 memo 的行不进入 component 加总，避免重复计数。

- [ ] **Step 5: 实现现金流量表 10 条检查**

严格实现原 Skill 的十条公式：三类流入小计、三类流出小计、三类净额，以及 `Net_Increase_Cash_Equivalent = Net_Operating_Cash_Flow + Net_Investment_Cash_Flow + Net_Financing_Cash_Flow + Exchange_Rate_Effect`。

- [ ] **Step 6: 实现利润表 4 条检查**

严格实现：

```text
Main_Business_Profit = Operating_Revenue - Operating_Cost - Business_Tax_Surcharges
Operating_Profit = Main_Business_Profit - Selling_Expenses - Administrative_Expenses - Financial_Expenses - Asset_Impairment_Loss + Fair_Value_Change_Income + Investment_Income
Total_Profit = Operating_Profit + Non_Operating_Income - Non_Operating_Expense
Net_Profit = Total_Profit - Income_Tax_Expense
```

- [ ] **Step 7: 实现流水与 other 结构校验**

流水不计算收入、支出、余额或汇总，只检查结构完整性；other 不改写 tags，只检查 tag 枚举、摘要非空和 section 页码非负。

- [ ] **Step 8: 运行测试**

Run:

```powershell
uv run pytest tests/agents/fetch/test_validators.py -q
uv run ruff check app/agents/fetch/validators.py tests/agents/fetch/test_validators.py
```

Expected: 22 条财务检查数量正确，0.10 元通过、0.11 元失败，缺失值为 skipped，流水无计算结果。

- [ ] **Step 9: 提交校验器**

```powershell
git add backend/app/agents/fetch/validators.py backend/tests/agents/fetch/test_validators.py
git commit -m "Info: add financial and structural validation"
```

### Task 7: 建立稳定运行事件与最小内存 Store

**Files:**
- Create: `backend/app/runtime/events.py`
- Create: `backend/app/stores/memory.py`
- Create: `backend/tests/runtime/test_events.py`
- Create: `backend/tests/stores/test_memory.py`

- [ ] **Step 1: 写事件和 Store 失败测试**

测试覆盖：

```python
async def test_run_store_returns_an_immutable_copy(run_store, sample_run_record):
    await run_store.create(sample_run_record)
    first = await run_store.get(sample_run_record.run_id)
    first.events.clear()
    second = await run_store.get(sample_run_record.run_id)
    assert len(second.events) == 1


async def test_conversation_store_groups_turns_without_persisting(conversation_store):
    conversation = await conversation_store.get_or_create(None)
    await conversation_store.append_turn(conversation.id, user_message="提取", run_id="run-1")
    loaded = await conversation_store.get(conversation.id)
    assert [turn.run_id for turn in loaded.turns] == ["run-1"]


def test_sse_frame_never_contains_private_payload(sample_stage_event):
    frame = encode_sse(sample_stage_event)
    assert frame.startswith("id:")
    assert "event: stage.started" in frame
    assert "api_key" not in frame.lower()
    assert "document_payload" not in frame
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/runtime/test_events.py tests/stores/test_memory.py -q
```

Expected: 事件和 Store 模块不存在导致失败。

- [ ] **Step 3: 定义公开运行事件**

事件类型固定：

```python
RunEventType = Literal[
    "run.started",
    "stage.started",
    "intent.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "validation.completed",
    "stage.completed",
    "run.completed",
    "run.failed",
]

PUBLIC_EVENT_TYPES: tuple[RunEventType, ...] = (
    "run.started",
    "stage.started",
    "intent.completed",
    "skill.selected",
    "capability.loaded",
    "model.request.completed",
    "validation.completed",
    "stage.completed",
    "run.completed",
    "run.failed",
)
```

`RunEvent` 必须含 `event_id: UUID`、`run_id: UUID`、UTC `timestamp`、`event_type`、`stage`、`status`、`message`、可选 `usage_delta`、可选 `error`、可选 `data`。`encode_sse()` 输出 `id:`、`event:`、单行 JSON `data:` 和两个换行；`data` 使用 `model_dump(mode='json', exclude_none=True)`。

- [ ] **Step 4: 定义 RunRecord 与 UsageSnapshot**

`UsageSnapshot` 字段固定为 `requests`、`tool_calls`、`input_tokens`、`output_tokens`、`cache_read_tokens`、`cache_write_tokens`、`total_tokens`，提供 `from_usage()` 和非负 `delta_from()`；`total_tokens` 直接取 `RunUsage.total_tokens`，缓存 Token 已包含在 input 中，不能再次加总。`RunRecord.status` 只允许 `pending|running|completed|failed|cancelled`，并保存请求 Thinking、实际 Thinking、模型、Intent、Skill、两个 stage、事件、总 Usage、校验摘要、trace/span ID、可选 Logfire URL 和安全错误。

- [ ] **Step 5: 实现最小 Store 接口**

`ConversationStore` 只包含 `get_or_create`、`get`、`append_turn`；`RunStore` 只包含 `create`、`append_event`、`update`、`get`。内存实现用 `asyncio.Lock` 保护写入，读写都使用 `model_copy(deep=True)`，不引入 Repository、Unit of Work 或文件持久化。

- [ ] **Step 6: 运行测试**

Run:

```powershell
uv run pytest tests/runtime/test_events.py tests/stores/test_memory.py -q
```

Expected: 测试通过；重建 Store 实例后旧数据不存在。

- [ ] **Step 7: 提交运行基础设施**

```powershell
git add backend/app/runtime/events.py backend/app/stores/memory.py backend/tests/runtime/test_events.py backend/tests/stores/test_memory.py
git commit -m "Info: add run events and memory stores"
```

### Task 8: 用 PydanticAI 2.21.0 构建两个 Run 的执行 Runtime

**Files:**
- Create: `backend/app/runtime/pydantic_runtime.py`
- Modify: `backend/app/runtime/events.py`
- Create: `backend/tests/runtime/test_pydantic_runtime.py`

- [ ] **Step 1: 写真实框架集成失败测试**

使用 PydanticAI `FunctionModel`，模型函数第一次看到 deferred catalog 时调用 `load_capability`，看到 `LoadCapabilityReturnPart` 后调用 `info.output_tools[0].name` 返回 Pydantic 结果。测试断言：

```python
async def test_intent_run_loads_only_intent_skill(runtime_with_function_model):
    result = await runtime_with_function_model.run_intent(
        prompt="classify",
        thinking_level=ThinkingLevel.HIGH,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )
    assert result.output.document_type is MaterialType.BALANCE_SHEET
    assert result.loaded_capabilities == {"document-type-routing"}


async def test_business_run_loads_only_selected_skill(runtime_with_function_model):
    result = await runtime_with_function_model.run_extraction(
        route=balance_route,
        prompt="extract",
        thinking_level=ThinkingLevel.LOW,
        usage=RunUsage(),
        usage_limits=UsageLimits(request_limit=8),
        emit=AsyncMock(),
    )
    assert result.loaded_capabilities == {"balance-sheet-extraction"}


async def test_same_thinking_level_reaches_both_runs(runtime_with_function_model):
    await run_two_test_calls(runtime_with_function_model, ThinkingLevel.MEDIUM)
    assert runtime_with_function_model.captured_thinking == [
        "medium", "medium", "medium", "medium"
    ]


async def test_shared_usage_counts_internal_model_requests(runtime_with_function_model):
    usage = RunUsage()
    await run_two_test_calls(runtime_with_function_model, ThinkingLevel.OFF, usage=usage)
    assert usage.requests == 4
```

测试还要断言事件 handler 收到 `capability.loaded`，但任何 `ThinkingPartDelta.content_delta` 都未写入公开事件。

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/runtime/test_pydantic_runtime.py -q
```

Expected: Runtime 不存在导致失败。

- [ ] **Step 3: 建立 Agent 缓存**

`PydanticFetchRuntime` 构造时接收同一个 `OpenAIChatModel`、`SkillRegistry` 和 `FetchRouteTable`，创建：

- 一个 `Agent[None, IntentResult]`，name 为 `fetch_intent_agent`，Capability 仅 `document-type-routing`。
- 每个唯一业务 Skill 一个 Agent；财务 Skill 输出 `FinancialStatementResult`，流水输出 `AccountStatementResult`，other 输出 `OtherMaterialResult`。
- 所有 Agent `retries=2`，固定 instructions 要求先加载唯一 Capability，再根据已加载 Skill 与 Pydantic schema 输出；不注册任意脚本或业务 Tool。

Agent 在服务启动时创建一次并复用；不同请求只传 run-level `model_settings`、`usage`、`usage_limits` 和 event handler。

- [ ] **Step 4: 实现两种执行方法**

核心调用必须保持：

```python
result = await agent.run(
    prompt,
    model_settings=model_settings_for_thinking(thinking_level),
    usage=usage,
    usage_limits=usage_limits,
    event_stream_handler=handler,
)
```

`run_intent()` 与 `run_extraction()` 各自只调用一次 `agent.run()`；返回 `RuntimeRunResult(output, usage_delta, loaded_capabilities, model_request_count)`。不得在 Runtime 内自动串联两个业务阶段。

- [ ] **Step 5: 实现框架事件翻译**

`event_stream_handler(ctx, events)`：

- 遇到 `FunctionToolCallEvent` 且 `part` 为 `LoadCapabilityCallPart`，记录待加载 ID，不发送 instructions。
- 遇到 `FunctionToolResultEvent` 且 `part` 为 `LoadCapabilityReturnPart`，发送 `capability.loaded`。
- 完成每个模型响应流后，用 `ctx.usage` 前后快照发送 `model.request.completed`。
- 对 `ThinkingPartDelta` 只记录“模型正在推理”的去重状态，不读取或输出 `content_delta`。
- 公开事件只依赖 PydanticAI 公共类型，不引用私有 `_deferred_capabilities`。

- [ ] **Step 6: 运行框架集成测试**

Run:

```powershell
uv run pytest tests/runtime/test_pydantic_runtime.py -q
uv run pyright app/runtime/pydantic_runtime.py app/runtime/events.py
```

Expected: 两个 `agent.run()`、四个 FunctionModel 请求、两个唯一 Capability、相同 Thinking 档位和无思维链泄漏全部通过。

- [ ] **Step 7: 提交 PydanticAI Runtime**

```powershell
git add backend/app/runtime/pydantic_runtime.py backend/app/runtime/events.py backend/tests/runtime/test_pydantic_runtime.py
git commit -m "Info: add staged PydanticAI runtime"
```

### Task 9: 实现可选 Logfire 与稳定 Trace 标识

**Files:**
- Create: `backend/app/observability/tracing.py`
- Create: `backend/tests/observability/test_tracing.py`

- [ ] **Step 1: 写 Trace 失败测试**

```python
def test_trace_url_uses_configured_template() -> None:
    manager = TraceManager(
        token=None,
        url_template="https://logfire.example/traces/{trace_id}?span={span_id}",
    )
    assert manager.format_url("a" * 32, "b" * 16) == (
        "https://logfire.example/traces/" + "a" * 32 + "?span=" + "b" * 16
    )


def test_invalid_trace_template_fails_at_startup() -> None:
    with pytest.raises(ValueError, match="trace_id"):
        TraceManager(token=None, url_template="https://example.invalid/static")


def test_logfire_configuration_disables_content_capture(monkeypatch) -> None:
    captured = {}
    monkeypatch.setattr(logfire, "configure", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(Agent, "instrument_all", lambda settings: captured.update(settings=settings))
    configure_observability(settings_with_logfire_token)
    assert captured["settings"].include_content is False


async def test_export_failure_does_not_fail_run(failing_trace_manager) -> None:
    async with failing_trace_manager.run_span("run-1") as handle:
        assert handle.trace_id is None
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/observability/test_tracing.py -q
```

Expected: tracing 模块不存在导致失败。

- [ ] **Step 3: 配置隐私安全的 Instrumentation**

仅在 `LOGFIRE_TOKEN` 非空时调用：

```python
logfire.configure(
    token=settings.logfire_token.get_secret_value(),
    send_to_logfire="if-token-present",
    service_name="xindai-agent-demo",
)
Agent.instrument_all(InstrumentationSettings(include_content=False))
```

不得启用 `instrument_httpx(capture_all=True)`；不得把 Prompt、文档 JSON、模型输出或 Skill 正文作为 span attribute。

- [ ] **Step 4: 实现 run_span 和 URL 模板**

`TraceManager.run_span(run_id)` 在配置可用时用 `logfire.span('fetch_agent_run', run_id=str(run_id))` 建立父 span，通过 OpenTelemetry 当前 `SpanContext` 得到 32 位 trace ID 和 16 位 span ID。模板只允许 `{trace_id}` 与 `{span_id}`，未知占位符或缺少 `{trace_id}` 在启动时失败。任何 Logfire 初始化或导出异常降级为无外链 Trace，不影响业务 Runner。

- [ ] **Step 5: 运行测试并提交**

Run:

```powershell
uv run pytest tests/observability/test_tracing.py -q
```

Expected: 测试通过，未配置 Token 时无网络行为。

```powershell
git add backend/app/observability/tracing.py backend/tests/observability/test_tracing.py
git commit -m "Info: add optional Logfire tracing"
```

### Task 10: 编排只属于取数 Agent 的完整两次 Run

**Files:**
- Create: `backend/app/agents/fetch/runner.py`
- Create: `backend/app/core/errors.py`
- Create: `backend/tests/agents/fetch/test_runner.py`

- [ ] **Step 1: 写取数链路失败测试**

使用 Fake Runtime 精确记录调用，覆盖：

```python
async def test_success_runs_intent_then_one_business_skill(fetch_runner, fake_runtime):
    result = await fetch_runner.run(sample_request, emit=AsyncMock())
    assert fake_runtime.calls == [
        ("intent", "document-type-routing", "medium"),
        ("extraction", "balance-sheet-extraction", "medium"),
    ]
    assert result.document_type is MaterialType.BALANCE_SHEET


async def test_unsupported_type_never_calls_second_run(fetch_runner, fake_runtime):
    fake_runtime.intent_output = invoice_intent
    with pytest.raises(UnsupportedMaterialTypeError):
        await fetch_runner.run(sample_request, emit=AsyncMock())
    assert [call[0] for call in fake_runtime.calls] == ["intent"]


async def test_financial_validation_warning_keeps_extracted_data(fetch_runner, fake_runtime):
    fake_runtime.extraction_output = unbalanced_result
    result = await fetch_runner.run(sample_request, emit=AsyncMock())
    assert result.status == "validation_warning"
    assert result.periods[0].fields


async def test_stage_messages_match_public_contract(fetch_runner, emitted_events):
    await fetch_runner.run(sample_request, emit=emitted_events.append)
    assert [event.message for event in emitted_events if event.message] == [
        "正在执行意图识别",
        "已加载 document-type-routing",
        "已识别 Balance_Sheet",
        "正在加载 balance-sheet-extraction",
        "已加载 balance-sheet-extraction",
        "正在执行结构化提取",
        "正在校验输出",
        "处理完成",
    ]
```

另测 Run 1 异常、Run 2 Pydantic 重试耗尽、UsageLimitExceeded 和取消都写入安全错误并停止后续阶段。

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/agents/fetch/test_runner.py -q
```

Expected: Runner 和错误类型不存在导致失败。

- [ ] **Step 3: 定义稳定错误码**

`AppError` 保存 `code`、公开 `message`、HTTP status、可选 stage；具体错误码固定为：`model_not_configured`、`invalid_document_payload`、`intent_run_failed`、`unsupported_material_type`、`extraction_run_failed`、`usage_limit_exceeded`、`client_disconnected`、`run_not_found`、`internal_error`。原始异常仅使用 Python logger 记录异常类型，不记录 Prompt、Key 或完整 payload。

- [ ] **Step 4: 实现 FetchAgentRunner**

Runner 构造依赖：`PydanticFetchRuntime`、`FetchRouteTable`、validator registry、`ConversationStore`、`RunStore`、`TraceManager`、模型名称和 `UsageLimits`。执行顺序固定：

1. 分配 `run_id` 和 `conversation_id`，创建 RunRecord，发送 `run.started`。
2. 发送“正在执行意图识别”，调用一次 `run_intent()`。
3. 记录 Intent，发送“已识别 X”。
4. Python Router 选择唯一业务 Skill；unsupported 立即失败。
5. 发送“正在加载 skill”，调用一次 `run_extraction()`；传入的 emit wrapper 在收到该 Skill 的 `capability.loaded` 后立刻发送“正在执行结构化提取”，因此公开顺序稳定为加载中、已加载、提取中。
6. 发送“正在校验输出”，调用 route 对应 Python validator；validator 统一接收 `(business_result, intent_result)`，财务和流水只核对 document_type，other 额外保证最终 tags 与 Run 1 tags 完全一致。
7. 保存总 Usage、两个阶段耗时、模型请求数、trace、校验和业务结果；发送 `run.completed`。
8. `run.completed.data.result` 只放 `FetchBusinessResult.model_dump(mode='json')`；run_id、Usage、耗时和 URL 位于事件其他字段与 RunRecord，不写入 result。

如果捕获 `asyncio.CancelledError`，Runner 必须把 RunRecord 更新为 `cancelled`、错误码设为 `client_disconnected` 后重新抛出；连接已断开时不尝试继续发送 SSE。

RunRecord 的 `effective_thinking` 使用 `ModelRuntime.effective_thinking()`，如 provider 不支持或忽略用户请求，链路页必须如实显示，不能简单复制 requested 值。

Prompt 由当前 `message` 与当前 `document_payload` 构造；conversation 只用于分组和 UI 对话，不把上一轮模型消息作为 PydanticAI message history，避免旧文档污染当前提取。

- [ ] **Step 5: 使用共享 Usage 和 Limits**

每个请求只创建一次：

```python
usage = RunUsage()
limits = UsageLimits(
    request_limit=settings.run_request_limit,
    total_tokens_limit=settings.run_total_token_limit,
    output_tokens_limit=settings.run_output_token_limit,
)
```

同一个 `usage` 和 `limits` 传给 Run 1 与 Run 2。阶段 Usage 由快照差值计算，两个阶段增量之和必须等于 RunRecord 总 Usage。

- [ ] **Step 6: 运行 Runner 测试**

Run:

```powershell
uv run pytest tests/agents/fetch/test_runner.py -q
uv run pyright app/agents/fetch/runner.py app/core/errors.py
```

Expected: 正常顺序、unsupported 停止、校验保留结果、Usage 合计和安全失败全部通过。

- [ ] **Step 7: 提交取数 Runner**

```powershell
git add backend/app/agents/fetch/runner.py backend/app/core/errors.py backend/tests/agents/fetch/test_runner.py
git commit -m "Info: add fetch agent two-run orchestration"
```

### Task 11: 暴露 FastAPI API、POST SSE 与应用生命周期

**Files:**
- Create: `backend/app/agents/contracts.py`
- Create: `backend/app/agents/registry.py`
- Create: `backend/app/core/services.py`
- Create: `backend/app/api/routes.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/api/conftest.py`
- Create: `backend/tests/api/test_routes.py`
- Create: `backend/tests/api/test_fetch_stream.py`

- [ ] **Step 1: 写 API 失败测试**

```python
def test_agents_are_three_independent_products(client):
    response = client.get("/api/agents")
    assert response.status_code == 200
    assert [(item["id"], item["status"]) for item in response.json()["items"]] == [
        ("fetch", "available"),
        ("analysis", "coming_soon"),
        ("report", "coming_soon"),
    ]


def test_skill_catalog_is_read_only(client):
    response = client.get("/api/agents/fetch/skills")
    assert response.status_code == 200
    assert len(response.json()["items"]) == 6
    assert client.post("/api/agents/fetch/skills", json={}).status_code == 405


def test_example_endpoint_returns_the_same_json(client, project_root):
    expected = json.loads(
        (project_root / "examples/fetch-agent/balance-sheet-input.json").read_text("utf-8")
    )
    assert client.get("/api/examples/fetch/balance-sheet").json() == expected


def test_run_endpoint_requires_configured_model(client_without_model):
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={"message": "提取", "document_payload": [], "thinking_level": "medium"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


def test_run_trace_returns_404_for_unknown_id(client):
    response = client.get("/api/runs/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "run_not_found"
```

SSE 测试使用 Fake Runner，按小块返回并断言：第一帧为 `run.started`，最后一帧为 `run.completed`；Content-Type 为 `text/event-stream`；连接生成器取消时 Fake Runner 收到取消。

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
uv run pytest tests/api -q
```

Expected: FastAPI 应用不存在导致失败。

- [ ] **Step 3: 实现 AgentRegistry 与服务容器**

`AgentRegistry` 只注册：

```python
AgentDescriptor(id="fetch", name="取数 Agent", status="available", route="/agents/fetch")
AgentDescriptor(id="analysis", name="分析 Agent", status="coming_soon", route=None)
AgentDescriptor(id="report", name="报告 Agent", status="coming_soon", route=None)
```

`AppServices` dataclass 保存 settings、registry、skill_registry、route_table、stores、trace_manager、可选 model_runtime、可选 pydantic_runtime 和 fetch_runner。测试通过 `create_app(services=test_services)` 注入，不使用模块级全局可变对象。

- [ ] **Step 4: 实现应用 lifespan**

`create_app()` 在 lifespan 启动时按顺序加载 Settings、SkillRegistry、RouteTable、Stores、TraceManager、ModelRuntime；仅在 Key 存在时创建 PydanticFetchRuntime 与 FetchAgentRunner。关闭时关闭 AsyncOpenAI client 并尝试 flush Logfire，flush 异常只记录警告。

添加 CORS origins，方法允许 `GET,POST,OPTIONS`，不允许凭证；`GET /api/health` 返回：

```json
{
  "status": "ok",
  "model_configured": false,
  "model": "deepseek-v4-flash",
  "skill_count": 6,
  "storage": "memory"
}
```

- [ ] **Step 5: 实现公开 GET API**

- `GET /api/agents`: 三个产品入口与固定模型名。
- `GET /api/agents/fetch/skills`: Skill 元数据，并用 RouteTable 反向计算 `material_types`；意图 Skill 标记为 `role=intent`。
- `GET /api/examples/fetch/balance-sheet`: 读取根目录示例，不缓存可变引用。
- `GET /api/runs/{run_id}`: 返回 RunRecord 的公开副本，包含内置链路数据和可选 Logfire URL，不包含 Prompt、文档 payload、Skill 正文或 Key。

- [ ] **Step 6: 实现 POST SSE**

预检请求与模型配置后：

```python
queue: asyncio.Queue[RunEvent] = asyncio.Queue()
task = asyncio.create_task(fetch_runner.run(request, emit=queue.put))

async def event_stream() -> AsyncIterator[str]:
    try:
        while True:
            event = await queue.get()
            yield encode_sse(event)
            if event.event_type in {"run.completed", "run.failed"}:
                break
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
```

返回 `StreamingResponse(event_stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})`。Runner 自己把异常转换成 `run.failed`；只有请求 schema 和模型未配置在流开始前使用普通 JSON 错误响应。

- [ ] **Step 7: 运行 API 测试**

Run:

```powershell
uv run pytest tests/api -q
uv run ruff check app tests/api
uv run pyright app
```

Expected: 六个 API、SSE 顺序、503、404 和取消全部通过。

- [ ] **Step 8: 提交 API**

```powershell
git add backend/app/agents/contracts.py backend/app/agents/registry.py backend/app/core/services.py backend/app/api/routes.py backend/app/main.py backend/tests/api
git commit -m "Info: expose FastAPI and SSE endpoints"
```

### Task 12: 建立前端路由、API 客户端和增量 SSE 协议

**Files:**
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/app/App.tsx`
- Create: `frontend/src/app/routes.tsx`
- Create: `frontend/src/api/http.ts`
- Create: `frontend/src/features/fetch-agent/types.ts`
- Create: `frontend/src/features/fetch-agent/services/fetchAgentApi.ts`
- Create: `frontend/src/features/fetch-agent/services/streamProtocol.ts`
- Create: `frontend/src/test/setup.ts`
- Create: `frontend/src/features/fetch-agent/services/streamProtocol.test.ts`
- Create: `frontend/src/api/http.test.ts`
- Create: `frontend/src/styles/tokens.css`
- Create: `frontend/src/styles/global.css`

- [ ] **Step 1: 写 SSE 与 HTTP 失败测试**

```typescript
it("parses partial and multiline SSE frames", () => {
  const first = parseSseFrames('id: 1\nevent: stage.started\ndata: {"message":"正在');
  expect(first.events).toEqual([]);
  const second = parseSseFrames(first.buffer + '执行"}\n\n');
  expect(second.events[0]).toMatchObject({
    id: "1",
    type: "stage.started",
    data: { message: "正在执行" },
  });
});

it("keeps business result separate from run metrics", () => {
  const state = consumeRunEvent(initialRunState(), completedEvent);
  expect(state.result).toEqual(completedEvent.data.result);
  expect(state.result).not.toHaveProperty("run_id");
  expect(state.metrics.runId).toBe(completedEvent.run_id);
});

it("turns JSON error envelopes into ApiError", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ error: { code: "model_not_configured", message: "模型未配置" } }), {
      status: 503,
      headers: { "Content-Type": "application/json" },
    }),
  ));
  await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject({
    code: "model_not_configured",
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
cd G:\idea\xindai-agent-demo\frontend
corepack pnpm test:run -- src/features/fetch-agent/services/streamProtocol.test.ts src/api/http.test.ts
```

Expected: 前端源文件不存在导致失败。

- [ ] **Step 3: 定义与后端一致的 TypeScript 类型**

`types.ts` 定义 `AgentDescriptor`、`SkillMetadata`、`ThinkingLevel`、`FetchRunRequest`、三类业务结果、`UsageSnapshot`、`RunEvent`、`RunRecordResponse`。SSE type 字符串与后端十个事件完全一致；`FetchBusinessResult` 使用 `result_kind` 判别联合。

- [ ] **Step 4: 实现通用 HTTP 和 POST 流客户端**

API 基址：

```typescript
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");
```

`openFetchRun(request, onEvent, signal)` 用 `fetch` POST JSON，非 2xx 先解析 `{error}`；成功后使用 `ReadableStreamDefaultReader` 与 `TextDecoder('utf-8')` 增量消费，不使用原生 `EventSource`，因为接口是 POST。

- [ ] **Step 5: 实现稳定 SSE parser 和 reducer**

Parser 只接受包含 `id`、`event`、`data` 的完整帧，支持 `\r\n`、分块、多行 data 和末尾残留。Reducer：

`fetchAgentApi` 在 parser 后把 SSE envelope 标准化为后端 `RunEvent`：校验 envelope `id == data.event_id`、`event == data.event_type`，然后传给 reducer；不让 UI 同时依赖两套事件字段。

- `run.started` 初始化 runId、conversationId、model 和 requested Thinking。
- stage/capability/model/validation 追加或更新过程项。
- `run.completed` 单独设置 result、metrics 与 success。
- `run.failed` 设置 error，保留过程面板。
- 未知事件忽略并保留原状态，避免后端扩展导致前端崩溃。

- [ ] **Step 6: 建立前端路由和全局视觉 Token**

路由固定 `/`、`/agents/fetch`、`/runs/:runId`，未知路由回首页。CSS variables 至少包含背景、surface、primary、accent、text、muted、border、success、warning、danger、shadow、radius 和字体；背景使用淡蓝灰与轻微径向渐变，不引入 Tailwind 或大型 UI 框架。

- [ ] **Step 7: 运行测试并提交**

Run:

```powershell
corepack pnpm test:run -- src/features/fetch-agent/services/streamProtocol.test.ts src/api/http.test.ts
corepack pnpm typecheck
```

Expected: 测试和类型检查通过。

```powershell
git add frontend/src frontend/package.json frontend/pnpm-lock.yaml frontend/vite.config.ts frontend/vitest.config.ts frontend/tsconfig*.json frontend/eslint.config.js frontend/index.html
git commit -m "Info: add frontend routing and stream protocol"
```

### Task 13: 实现三个独立 Agent 卡片首页

**Files:**
- Create: `frontend/src/pages/AgentHomePage.tsx`
- Create: `frontend/src/styles/agent-home.css`
- Create: `frontend/src/pages/AgentHomePage.test.tsx`

- [ ] **Step 1: 写首页失败测试**

```typescript
it("renders three independent agent cards and only fetch is actionable", async () => {
  render(<AgentHomePage />, { wrapper: MemoryRouter });
  expect(screen.getByText("取数 Agent")).toBeInTheDocument();
  expect(screen.getByText("分析 Agent")).toBeInTheDocument();
  expect(screen.getByText("报告 Agent")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /进入取数 Agent/ })).toHaveAttribute("href", "/agents/fetch");
  expect(screen.queryByRole("link", { name: /进入分析 Agent/ })).not.toBeInTheDocument();
  expect(screen.getAllByText("即将支持")).toHaveLength(2);
});

it("does not render three tab switches", () => {
  render(<AgentHomePage />, { wrapper: MemoryRouter });
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
});
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
corepack pnpm test:run -- src/pages/AgentHomePage.test.tsx
```

Expected: 页面不存在导致失败。

- [ ] **Step 3: 实现首页卡片**

页面读取 `/api/agents`，加载失败时使用同样三个静态产品描述并显示服务离线提示，但不伪装取数可运行。卡片使用 Lucide `DatabaseZap`、`ChartNoAxesCombined`、`FileText`；取数卡有按钮与轻量 Framer Motion hover，分析和报告卡显示 disabled badge。

布局要求：桌面端三卡片水平居中，卡片大小略有层次但不形成 tab；移动端纵向；标题区说明“选择一个独立 Agent 开始工作”，不暗示自动流水线。

- [ ] **Step 4: 运行测试与视觉构建**

Run:

```powershell
corepack pnpm test:run -- src/pages/AgentHomePage.test.tsx
corepack pnpm build
```

Expected: 测试通过，Vite build 成功。

- [ ] **Step 5: 提交首页**

```powershell
git add frontend/src/pages/AgentHomePage.tsx frontend/src/pages/AgentHomePage.test.tsx frontend/src/styles/agent-home.css
git commit -m "Info: add independent agent home cards"
```

### Task 14: 实现左侧 JSON 数据区、Thinking 与 Skill 抽屉

**Files:**
- Create: `frontend/src/pages/FetchAgentPage.tsx`
- Create: `frontend/src/features/fetch-agent/components/JsonInputPanel.tsx`
- Create: `frontend/src/features/fetch-agent/components/ThinkingSelector.tsx`
- Create: `frontend/src/features/fetch-agent/components/SkillDrawer.tsx`
- Create: `frontend/src/styles/fetch-agent.css`
- Create: `frontend/src/features/fetch-agent/components/JsonInputPanel.test.tsx`
- Create: `frontend/src/features/fetch-agent/components/ThinkingSelector.test.tsx`
- Create: `frontend/src/features/fetch-agent/components/SkillDrawer.test.tsx`

- [ ] **Step 1: 写交互失败测试**

```typescript
it("loads, formats and resets the balance sheet example", async () => {
  const user = userEvent.setup();
  render(<JsonInputPanel value="{}" onChange={onChange} />);
  await user.click(screen.getByRole("button", { name: "载入测试数据" }));
  expect(fetchBalanceSheetExample).toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "格式化" }));
  expect(onChange).toHaveBeenLastCalledWith(expect.stringContaining("\n  "));
  await user.click(screen.getByRole("button", { name: "重置" }));
  expect(onChange).toHaveBeenLastCalledWith(defaultExampleText);
});

it("blocks invalid JSON", async () => {
  render(<JsonInputPanel value="{" onChange={vi.fn()} />);
  expect(screen.getByText("JSON 格式错误")).toBeInTheDocument();
  expect(screen.getByTestId("json-validity")).toHaveAttribute("data-valid", "false");
});

it("switches among four thinking levels", async () => {
  const onChange = vi.fn();
  render(<ThinkingSelector value="medium" onChange={onChange} disabled={false} />);
  await userEvent.click(screen.getByRole("button", { name: "高" }));
  expect(onChange).toHaveBeenCalledWith("high");
});

it("renders skills read-only", async () => {
  render(<SkillDrawer open skills={skills} onClose={vi.fn()} />);
  expect(screen.getByText("balance-sheet-extraction")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /删除|编辑|启停|上传/ })).not.toBeInTheDocument();
});
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
corepack pnpm test:run -- src/features/fetch-agent/components
```

Expected: 组件不存在导致失败。

- [ ] **Step 3: 实现 JSON 面板**

使用原生 `<textarea spellCheck={false}>`，不增加重型编辑器。状态分为当前文本、最后成功载入的示例文本和解析结果。按钮行为：载入调用 API；格式化只在合法 JSON 时 `JSON.stringify(parsed, null, 2)`；重置恢复最后载入示例；合法状态显示 block 数量，非法状态显示首个 `JSON.parse` 错误但不输出完整数据。

- [ ] **Step 4: 实现 Thinking 和 Skill 抽屉**

Thinking 为四个 segmented buttons：关闭、低、中、高；运行中 disabled；旁边说明“影响本次两个 Run，不切换模型”。Skill 抽屉展示 ID、description、材料类型、role、enabled 和 hash 前 12 位；打开时加载 `/api/agents/fetch/skills`，失败显示重试按钮。

- [ ] **Step 5: 建立取数页骨架**

桌面端：页面顶部返回首页、取数标题、模型只读 badge、Skill 按钮和服务状态；主体左侧固定 `clamp(300px, 32vw, 420px)` JSON panel，右侧为最小宽度 0 的对话区域。移动端改为上下布局。此任务只放置右侧空状态与消息输入容器，不连接运行逻辑。

- [ ] **Step 6: 运行测试与构建**

Run:

```powershell
corepack pnpm test:run -- src/features/fetch-agent/components
corepack pnpm typecheck
corepack pnpm build
```

Expected: JSON、Thinking、Skill 只读行为通过，构建成功。

- [ ] **Step 7: 提交取数页输入区**

```powershell
git add frontend/src/pages/FetchAgentPage.tsx frontend/src/features/fetch-agent/components frontend/src/styles/fetch-agent.css
git commit -m "Info: add fetch input and skill controls"
```

### Task 15: 实现对话、可折叠过程、结果和运行指标

**Files:**
- Create: `frontend/src/features/fetch-agent/hooks/useFetchRun.ts`
- Create: `frontend/src/features/fetch-agent/components/ChatComposer.tsx`
- Create: `frontend/src/features/fetch-agent/components/ExecutionTimeline.tsx`
- Create: `frontend/src/features/fetch-agent/components/ResultPanel.tsx`
- Create: `frontend/src/features/fetch-agent/components/RunMetrics.tsx`
- Modify: `frontend/src/pages/FetchAgentPage.tsx`
- Modify: `frontend/src/styles/fetch-agent.css`
- Create: `frontend/src/features/fetch-agent/hooks/useFetchRun.test.tsx`
- Create: `frontend/src/features/fetch-agent/components/ExecutionTimeline.test.tsx`
- Create: `frontend/src/pages/FetchAgentPage.test.tsx`

- [ ] **Step 1: 写运行状态失败测试**

```typescript
it("submits current message, JSON and thinking level together", async () => {
  const { result } = renderHook(() => useFetchRun());
  await act(() => result.current.start({
    message: "请提取资产负债表",
    documentText: '[{"type":"table"}]',
    thinkingLevel: "high",
  }));
  expect(openFetchRun).toHaveBeenCalledWith(
    expect.objectContaining({
      message: "请提取资产负债表",
      document_payload: [{ type: "table" }],
      thinking_level: "high",
    }),
    expect.any(Function),
    expect.any(AbortSignal),
  );
});

it("is expanded while running and collapses after success", () => {
  const { rerender } = render(<ExecutionTimeline status="running" events={events} durationMs={0} />);
  expect(screen.getByRole("region", { name: "执行过程" })).toBeVisible();
  rerender(<ExecutionTimeline status="completed" events={events} durationMs={1530} />);
  expect(screen.getByText(/处理完成 · 2 次 Run · 1.53 秒/)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "执行过程" })).not.toBeInTheDocument();
});

it("stays expanded and focuses the failed stage", () => {
  render(<ExecutionTimeline status="failed" events={failedEvents} durationMs={800} />);
  expect(screen.getByRole("region", { name: "执行过程" })).toBeVisible();
  expect(screen.getByTestId("failed-stage")).toHaveTextContent("结构化提取");
});

it("renders result separately from platform metrics", () => {
  render(<FetchAgentPage />);
  emitCompletedRun();
  expect(screen.getByRole("region", { name: "取数结果" })).toHaveTextContent("Total_Assets");
  expect(screen.getByRole("region", { name: "运行信息" })).toHaveTextContent("Token");
  expect(screen.getByRole("region", { name: "取数结果" })).not.toHaveTextContent("run_id");
});
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
corepack pnpm test:run -- src/features/fetch-agent/hooks/useFetchRun.test.tsx src/features/fetch-agent/components/ExecutionTimeline.test.tsx src/pages/FetchAgentPage.test.tsx
```

Expected: hook 和组件不存在导致失败。

- [ ] **Step 3: 实现 useFetchRun**

状态包含 `conversationId`、chat messages、events、status、result、metrics、error 和当前 AbortController。`start()` 每次重新解析当前 JSON，追加用户消息，清空上一轮过程但保留聊天历史，提交当前 conversationId；收到 `run.completed` 时追加一个包含业务结果的 assistant message。`cancel()` 中止 fetch 并显示“本次运行已取消”，不自动重试。

- [ ] **Step 4: 实现可折叠执行过程**

过程项按稳定事件映射为：意图识别、Skill 加载、结构化提取、输出校验、完成；相同 `event_id` 去重。运行中展开并自动滚动最新项；成功后自动折叠，摘要使用 `处理完成 · 2 次 Run · 1.53 秒` 这一格式并替换为实际耗时，另以小字显示模型请求数；失败保持展开并给失败项红色边框。用户手动展开后不被重复事件强制折叠。

- [ ] **Step 5: 实现结果和指标**

`ResultPanel` 按 `result_kind`：财务结果展示基本信息、年度切换、字段表格和校验 badge；流水展示 metadata 和可横向滚动的交易表；other 展示 tags、摘要和 sections。`RunMetrics` 单独显示模型、requested/effective Thinking、Run 数 2、模型请求数、输入/输出/总 Token、缓存 Token、耗时和“查看链路”链接 `/runs/:runId`。

- [ ] **Step 6: 连接页面与输入校验**

发送按钮仅在消息非空、JSON 合法、服务在线且未运行时启用；Enter 发送、Shift+Enter 换行；运行中显示停止按钮。页面不提供模型选择器，模型名称只读。

- [ ] **Step 7: 运行前端测试与构建**

Run:

```powershell
corepack pnpm test:run
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm build
```

Expected: 全部前端测试通过；过程折叠、结果分离和 Thinking 请求参数符合规格。

- [ ] **Step 8: 提交取数交互**

```powershell
git add frontend/src/features/fetch-agent frontend/src/pages/FetchAgentPage.tsx frontend/src/styles/fetch-agent.css
git commit -m "Info: add fetch conversation and run feedback"
```

### Task 16: 实现内置 Run 链路页与可选 Logfire 外链

**Files:**
- Create: `frontend/src/pages/RunTracePage.tsx`
- Create: `frontend/src/styles/run-trace.css`
- Create: `frontend/src/pages/RunTracePage.test.tsx`
- Modify: `frontend/src/features/fetch-agent/services/fetchAgentApi.ts`

- [ ] **Step 1: 写链路页失败测试**

```typescript
it("renders two run stages, capability loads, usage and validation", async () => {
  vi.mocked(fetchRunTrace).mockResolvedValue(sampleTrace);
  renderTracePage("run-1");
  expect(await screen.findByText("Run 1 · 意图识别")).toBeInTheDocument();
  expect(screen.getByText("Run 2 · 结构化提取")).toBeInTheDocument();
  expect(screen.getByText("document-type-routing")).toBeInTheDocument();
  expect(screen.getByText("balance-sheet-extraction")).toBeInTheDocument();
  expect(screen.getByText(/输入 Token/)).toBeInTheDocument();
  expect(screen.getByText(/资产 = 负债 \+ 所有者权益/)).toBeInTheDocument();
});

it("shows external trace only when backend returns a URL", async () => {
  vi.mocked(fetchRunTrace).mockResolvedValue({ ...sampleTrace, logfire_url: null });
  renderTracePage("run-1");
  expect(await screen.findByText("Run 1 · 意图识别")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "在 Logfire 中查看" })).not.toBeInTheDocument();
});

it("renders the expired in-memory state", async () => {
  vi.mocked(fetchRunTrace).mockRejectedValue(new ApiError("run_not_found", "运行不存在", 404));
  renderTracePage("missing");
  expect(await screen.findByText("该运行不存在或服务已重启")).toBeInTheDocument();
});
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
corepack pnpm test:run -- src/pages/RunTracePage.test.tsx
```

Expected: 链路页不存在导致失败。

- [ ] **Step 3: 实现链路数据请求**

`fetchRunTrace(runId)` 对 UUID 做 `encodeURIComponent`，调用 `GET /api/runs/{runId}`；404 保留 `run_not_found` 供页面显示内存过期提示，不重试或创建新 Run。

- [ ] **Step 4: 实现链路页**

页面区域：

- 顶部：状态、模型、requested/effective Thinking、开始时间、总耗时、返回取数页。
- 时间线：Run 1、Python Router、Run 2、Python validation，显示 Capability 和每次模型请求。
- Usage：阶段与总计表，阶段合计与总计不一致时显示警告。
- 校验：每条 passed/failed/skipped、expected、actual、difference、missing_fields。
- 错误：失败 stage、公开 code 和 message。
- 外链：只有 `logfire_url` 非空时显示，使用 `target="_blank" rel="noreferrer"`。

页面不得展示 Prompt、完整文档 JSON、Skill 正文、原始模型输出、Key 或思维链。

- [ ] **Step 5: 运行测试与构建**

Run:

```powershell
corepack pnpm test:run -- src/pages/RunTracePage.test.tsx
corepack pnpm build
```

Expected: 正常、无外链和运行过期三种状态通过。

- [ ] **Step 6: 提交链路页**

```powershell
git add frontend/src/pages/RunTracePage.tsx frontend/src/pages/RunTracePage.test.tsx frontend/src/styles/run-trace.css frontend/src/features/fetch-agent/services/fetchAgentApi.ts
git commit -m "Info: add built-in run trace page"
```

### Task 17: 完成启动、API、模型适配与 Skill 文档

**Files:**
- Create: `README.md`
- Create: `docs/api.md`
- Create: `docs/model-adapter.md`
- Create: `docs/skills.md`
- Create: `backend/tests/test_docs.py`

- [ ] **Step 1: 写文档契约失败测试**

```python
from pathlib import Path

from app.runtime.events import PUBLIC_EVENT_TYPES


def test_required_docs_exist_and_never_contain_secret_examples(project_root: Path) -> None:
    paths = [
        project_root / "README.md",
        project_root / "docs/api.md",
        project_root / "docs/model-adapter.md",
        project_root / "docs/skills.md",
    ]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert "sk-" not in text
        assert "DEEPSEEK_API_KEY=" in text or path.name != "model-adapter.md"


def test_api_doc_lists_every_public_event(project_root: Path) -> None:
    text = (project_root / "docs/api.md").read_text(encoding="utf-8")
    for event in PUBLIC_EVENT_TYPES:
        assert event in text
```

- [ ] **Step 2: 运行测试确认失败**

Run:

```powershell
cd G:\idea\xindai-agent-demo\backend
uv run pytest tests/test_docs.py -q
```

Expected: 文档不存在导致失败。

- [ ] **Step 3: 编写根 README**

README 必须包含：

1. 产品边界：三个独立 Agent、只实现取数、两次 Run 只属于取数。
2. 目录结构和架构摘要。
3. 前置条件：`uv`、Python 3.12/3.13、Node、Corepack/pnpm。
4. 复制 `backend/.env.example` 为 `.env`，由用户自行写入 Key。
5. 后端命令 `uv sync --dev`、`uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000`。
6. 前端命令 `corepack pnpm install`、`corepack pnpm dev`。
7. 页面地址：首页、取数、链路 API 和健康检查。
8. 后端/前端测试、lint、typecheck、build 命令。
9. 内存数据重启清空、没有 OCR/上传、没有生产部署能力。

- [ ] **Step 4: 编写模型适配文档**

`docs/model-adapter.md` 明确：

```text
OpenAI-compatible base_url: https://api.deepseek.com
Anthropic-compatible base_url: https://api.deepseek.com/anthropic
Project runtime protocol: OpenAI Chat via OpenAIChatModel + DeepSeekProvider
Default model: deepseek-v4-flash
Alternative configured model: deepseek-v4-pro
```

说明本项目不实现第二套 Anthropic adapter；`AsyncOpenAI` 接收可配置 base URL，再交给 `DeepSeekProvider(openai_client=...)` 保留 DeepSeek profile；Thinking 使用 `ModelSettings(thinking=...)`；模型实例在启动时固定；API Key 只读取环境；给出 models endpoint 连通性命令时只引用 `$env:DEEPSEEK_API_KEY`，不包含真实值。

- [ ] **Step 5: 编写 API 与 Skill 文档**

`docs/api.md` 给出六个 endpoint、完整请求/响应示例、POST SSE framing、十个事件、错误码、断线取消、业务 result 与平台 metadata 边界。

`docs/skills.md` 给出六个目录、原文件映射、Agent Skills frontmatter、Harness 0.14.0 immediate-child 发现规则、`include` 只暴露一个 Skill、bundled scripts 不执行、修改后重启、前端只读、材料类型路由表和 unsupported 停止规则。

- [ ] **Step 6: 运行文档测试并提交**

Run:

```powershell
uv run pytest tests/test_docs.py -q
```

Expected: 文档齐全、事件齐全、没有 `sk-` Key 示例。

```powershell
git add README.md docs/api.md docs/model-adapter.md docs/skills.md backend/tests/test_docs.py
git commit -m "Info: document setup API model and skills"
```

### Task 18: 全量验证、真实模型冒烟与安全审计

**Files:**
- Verify all planned files
- Modify only defects found by verification

- [ ] **Step 1: 运行后端完整质量门禁**

Run:

```powershell
cd G:\idea\xindai-agent-demo\backend
uv sync --dev --locked
uv run pytest -q
uv run ruff check app tests
uv run pyright app
```

Expected: 全部测试通过，Ruff/Pyright 退出码 0；输出中没有 API Key 或文档 payload。

- [ ] **Step 2: 运行前端完整质量门禁**

Run:

```powershell
cd G:\idea\xindai-agent-demo\frontend
corepack pnpm install --frozen-lockfile
corepack pnpm test:run
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm build
```

Expected: 全部测试通过，lint/typecheck/build 成功。

- [ ] **Step 3: 启动本地服务并验证无 Key 模式**

在两个终端分别运行：

```powershell
cd G:\idea\xindai-agent-demo\backend
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
cd G:\idea\xindai-agent-demo\frontend
corepack pnpm dev --host 127.0.0.1
```

验证：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/agents
Invoke-RestMethod http://127.0.0.1:8000/api/agents/fetch/skills
```

Expected: 页面、Agent 和 Skill 可访问；`model_configured=false`；运行请求得到 `model_not_configured`，服务不崩溃。

- [ ] **Step 4: 做桌面与移动视觉验收**

在浏览器检查：

- 1440x900：首页三卡片、取数页左右布局、过程折叠和链路页无横向溢出。
- 390x844：首页纵向、取数页上下布局、Thinking 四档可点击、结果表可横向滚动。
- 首页没有三 tab；分析/报告不可进入；Skill 抽屉无编辑控件；运行中过程展开；成功后自动折叠；失败保持展开。

如视觉不满足“简洁、专业、现代银行科技风”，只调整 CSS Token、间距、字号、渐变、阴影与响应式，不增加新的产品功能或 UI 框架。

- [ ] **Step 5: 在用户自行配置进程环境后执行真实 DeepSeek 冒烟**

先检查，不在命令中写 Key：

```powershell
if (-not $env:DEEPSEEK_API_KEY) { throw '请先在当前 PowerShell 进程设置 DEEPSEEK_API_KEY。' }
$env:DEEPSEEK_BASE_URL = 'https://api.deepseek.com'
$env:DEEPSEEK_MODEL = 'deepseek-v4-flash'
```

启动后端，再用一个临时请求 JSON 文件或 API 客户端提交 `examples/fetch-agent/balance-sheet-input.json`，message 为“请提取这份资产负债表”，Thinking 为 `medium`。验证：

- Run 1 返回 `Balance_Sheet`。
- Python Router 选择 `balance-sheet-extraction`。
- Run 2 返回 `FinancialStatementResult`。
- Harness 记录两个 Capability load。
- `RunUsage.requests` 反映实际内部模型请求，通常为 4，不错误显示为 2。
- 结果含财务校验；业务 result 不含 run_id、URL 和 Token。
- `/api/runs/{run_id}` 可查看两阶段、Usage 和校验。
- Logfire 未配置时无外链；配置 Token 与 URL 模板时外链只出现在链路页。

- [ ] **Step 6: 运行密钥和隐私扫描**

只输出匹配文件名，不输出匹配内容：

```powershell
cd G:\idea\xindai-agent-demo
$trackedSecretFiles = git grep -l -E 'sk-[A-Za-z0-9]{20,}' -- .
if ($LASTEXITCODE -eq 0) { $trackedSecretFiles; throw 'Tracked secret-like value found.' }
if ($LASTEXITCODE -ne 1) { throw 'git grep failed.' }
git check-ignore backend/.env
git grep -l -i -E 'document_payload|reasoning_content|thinking_delta' -- backend/app frontend/src
```

Expected: tracked secret 文件数为 0；`backend/.env` 被忽略；最后一条只允许类型定义、请求处理和明确丢弃思维内容的位置，不能出现把完整 payload 或 reasoning 写入事件、RunStore 或日志的代码。

- [ ] **Step 7: 核验 Git、依赖版本和文件完整性**

Run:

```powershell
git status --short
git diff --check
git log --oneline --decorate -12
cd backend
uv run python -c "from importlib.metadata import version; assert version('pydantic-ai-slim') == '2.21.0'; assert version('pydantic-ai-harness') == '0.14.0'; print('versions-ok')"
cd ..
Get-FileHash -Algorithm SHA256 docs\superpowers\specs\2026-07-31-xindai-agent-demo-design.md
Get-FileHash -Algorithm SHA256 docs\superpowers\plans\2026-07-31-xindai-agent-demo.md
```

Expected: 工作树干净，`git diff --check` 通过，版本输出 `versions-ok`，两个文档均有 SHA-256。

- [ ] **Step 8: 提交验证中产生的必要修正**

只有前面门禁发现并修复了计划内缺陷时执行：

```powershell
$changedFiles = @(git diff --name-only)
if ($changedFiles.Count -eq 0) { throw 'No verification fixes to commit.' }
git add -- $changedFiles
git commit -m "Info: complete xindai agent demo verification"
```

如果没有修正，不创建空提交。最终交付报告包含：自动测试数量、静态检查、前端构建、真实模型结果、Capability/Run/模型请求数、密钥扫描、已知本地 Demo 限制、提交 SHA 和主要文件 SHA-256。
