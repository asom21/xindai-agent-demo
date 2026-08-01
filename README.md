# 信贷 Agent Demo

这是一个面向信贷材料处理场景的 Agent Runtime 演示项目。产品层提供三个独立 Agent 产品入口：
取数 Agent、分析 Agent、报告 Agent。第一期只实现取数 Agent；分析 Agent 和报告 Agent 标记为
coming soon，不能把三者描述成固定的 Agent-to-Agent 流水线。

取数 Agent 内部会依次执行两次 `agent.run()`：第一次识别材料类型，Python Router 根据受控配置选路，
第二次执行结构化提取。这个“两次 Run”只属于取数产品，不是全平台统一 Agent pipeline。一次
`agent.run()` 可能产生多次模型请求，例如加载延迟 Capability 或重试，因此两次 Run 与实际模型请求数
不是同一个指标。

## 技术与架构

- 后端：FastAPI、PydanticAI 2.21.0、PydanticAI Harness 0.14.0。
- 前端：React、Vite、TypeScript，和后端分离部署；开发服务器将 `/api` 代理到后端。
- 模型：`OpenAIChatModel + DeepSeekProvider`，模型在后端服务启动时确定。
- 能力：Skill/Tool 解耦。Skill instructions 按需加载；Tool 的注册与权限由 Runtime 单独治理，
  不从 Skill 目录推导静态绑定关系。
- 运行状态：ConversationStore 和 RunStore 保留接口边界，第一版实现为进程内内存存储。
- 浏览器协议：HTTP 获取目录和 Trace，SSE 传输取数过程的稳定公开事件；不会展示原始思维链。

## 目录结构

```text
.
├── backend/
│   ├── app/
│   │   ├── agents/          # Agent 目录、取数请求/结果、路由与 runner
│   │   ├── api/             # FastAPI 路由
│   │   ├── core/            # 配置、服务组合和公开错误
│   │   ├── runtime/         # 模型、Skill 快照、PydanticAI Runtime、事件
│   │   ├── stores/          # ConversationStore/RunStore 及内存实现
│   │   └── main.py          # FastAPI application factory
│   ├── config/              # 取数材料路由配置
│   ├── skills/fetch/        # 六个只读 Agent Skills
│   └── tests/
├── frontend/
│   └── src/                 # 页面、API 客户端、SSE 协议和组件
├── examples/fetch-agent/    # 可通过 API 读取的结构化示例
└── docs/                    # API、模型适配和 Skill 文档
```

## 前置条件

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 或 3.13
- Node.js
- pnpm；可以由 Corepack 管理项目声明的 pnpm 版本

## 配置

以下所有命令块都假定从仓库根目录开始执行；每个代码块是独立入口，不要在已经进入 `backend` 或
`frontend` 后重复执行相对 `Set-Location`。启动前端和后端时请打开两个独立新终端，并让两个终端都
先定位到仓库根目录，再分别执行对应启动命令。

在 `backend` 目录复制示例文件，再由使用者自行设置模型密钥。仓库、日志、截图和测试快照中都不应
保存真实值。

```powershell
Set-Location backend
Copy-Item .env.example .env
```

`backend/.env` 至少保留以下配置项，并在等号后自行填入本机值：

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
```

完整字段见 `backend/.env.example` 和 [模型适配说明](docs/model-adapter.md)。未配置密钥时，目录、
健康检查、Skill 和示例接口仍可使用，但取数运行接口返回 `model_not_configured`。

## 启动后端

```powershell
Set-Location backend
uv sync --dev
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

默认后端地址为 `http://127.0.0.1:8000`。

## 启动前端

```powershell
Set-Location frontend
corepack enable
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

如果环境已经提供可用的 pnpm 命令，也可以直接执行：

```powershell
pnpm install --frozen-lockfile
pnpm dev
```

Vite 默认页面地址为 `http://localhost:5173`。如后端不在默认地址，可在前端环境中设置
`VITE_BACKEND_ORIGIN`。

## 页面与接口入口

| 入口 | 用途 |
| --- | --- |
| `/` | 三个独立 Agent 的首页目录 |
| `/agents/fetch` | 已实现的取数 Agent 页面 |
| `/runs/:runId` | 运行 Trace 页面，`:runId` 替换为真实 UUID |
| `/api/health` | 后端健康状态、模型配置状态、模型名和 Skill 数量 |
| `/api/agents` | Agent 产品目录 |
| `/api/agents/fetch/skills` | 取数 Skill 只读目录 |
| `/api/examples/fetch/balance-sheet` | 结构化资产负债表示例 |
| `/api/agents/fetch/runs` | 创建取数运行并返回 SSE |
| `/api/runs/{run_id}` | 查询内存中的公开运行记录 |

完整协议见 [API 文档](docs/api.md)，Skill 规则见 [Skill 文档](docs/skills.md)。

## 验证命令

后端：

```powershell
Set-Location backend
uv run pytest -q
uv run ruff check app tests
uv run pyright app
```

前端：

```powershell
Set-Location frontend
pnpm test
pnpm test:run
pnpm lint
pnpm typecheck
pnpm build
```

`pnpm test` 进入 Vitest 交互模式；自动化门禁通常使用 `pnpm test:run`。

## Demo 限制

- Conversation 和 Run 数据只在内存中，后端重启后清空，不构成持久会话。
- 当前没有数据库、跨进程状态恢复或生产级高可用保证。
- 当前没有 OCR、文件上传、用户鉴权、租户隔离或生产部署方案；输入是已结构化的 JSON 文档块。
- 分析 Agent 和报告 Agent 尚未实现，不能通过取数内部的两次 Run 推断其业务流程。
- 前端只展示稳定事件、摘要、Usage、结果和公开 Trace 元数据，不承诺也不展示模型原始思维链。
- 日志和 Trace 边界不应包含完整文档 payload、Skill 正文、模型 raw output 或敏感配置。
