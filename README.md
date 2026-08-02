# 信贷 Agent Demo

这是一个面向信贷材料处理场景的 Agent Runtime 演示项目。产品层提供三个独立 Agent 产品入口：
取数 Agent、分析 Agent、报告 Agent。第一期只实现取数 Agent；分析 Agent 和报告 Agent 标记为
coming soon，不能把三者描述成固定的 Agent-to-Agent 流水线。

取数 Agent 的 Run 1 输出 `FetchDecision`：可处理材料返回 `route`，由 Python Router 根据受控配置选路；
普通对话、缺少材料、分析/报告等越界请求返回 `respond`，直接生成自然语言答复。只有 `route` 分支才
执行 Run 2 的结构化提取，因此一次业务请求实际执行 1 或 2 次 `agent.run()`。这个条件编排只属于取数
产品，不是全平台统一 Agent pipeline；`RunUsage.requests`/`model_request_count` 统计模型请求数，也不能
与业务 Run 数混用。

空、缺失或纯空白材料是应用层硬边界：即使 Run 1 错误返回 `route`，Runner 也会改为
`missing_document` 直接回答，不持久化虚假意图或 Skill，更不会执行 Run 2。`unsupported_material` 只能
由 Python Router 在识别类型没有 YAML 路由时生成，模型的 `respond` 输出不能使用该原因。

## 当前版本能做什么

- 在首页查看取数、分析、报告三个独立 Agent；只有取数 Agent 可进入运行页面。
- 在单列取数对话工作台中提交本轮任务；顶部案例入口显示当前案例、字符数和修改状态，不再常驻大型
  JSON 面板。
- 通过双栏案例弹窗搜索、选择、预览和临时编辑只读测试案例，也可以切换为自定义输入；案例正文按需
  加载，浏览器副本不会回写仓库文件。
- 把自然语言、Markdown 或看起来像 JSON 的材料都按原始文本提交，后端不执行 JSON 解析；后端 API
  合同接受省略、`null` 或空字符串，当前页面会把省略、空字符串和纯空白统一提交为 `null`，因此
  自定义空输入也能用于纯对话。
- 使用 PydanticAI 先完成请求路由：Run 1 可以直接回答，也可以把可处理材料交给 Python Router；只有
  后一种路径再执行 Run 2 的结构化提取。
- 通过 PydanticAI Harness 按需加载意图 Skill 或唯一业务 Skill，不把全部 Skill 一次性交给模型。
- 前端提供“普通思考”和“深度思考”两档，分别提交 `low` 和 `high`；若存在 Run 2，它与 Run 1
  使用同一档位且不会切换模型。
- 在运行中展示可折叠的阶段反馈、模型请求数、Token、耗时和实际生效的 Thinking 档位；长聊天消息
  默认折叠约 5 行，可展开或收起。
- Run 2 按 Skill 路由声明的 `output_mode=json|markdown|text` 复用通用 Agent；JSON 只做合法对象校验，
  新增 Skill 不需要增加 Python 业务结果模型或 validator。
- 把所有最终结果作为取数 Agent 的对话消息展示：JSON 支持格式化和复制，流水 Markdown 支持
  GFM 表格，other 与直接回答按普通文本展示；长结果默认折叠并可展开。
- 运行信息默认折叠，但标题和模型请求数、总 Token、耗时摘要始终可见；终态指标以
  `run.completed`/`run.failed` 为准并覆盖过程累计。
- SSE 建立后立即发送首个注释心跳，空闲心跳间隔和前端失活阈值由后端配置并通过健康接口公开；响应
  保留 `no-cache, no-transform`、`X-Accel-Buffering: no` 和 `Connection: keep-alive`。心跳只更新连接
  活动，不进入业务时间线；SSE 建立前的 4xx/5xx 失败只展示安全错误，不伪造时间线或指标。
- 在独立链路页查看实际发生的 1 或 2 次 Run、Skill 选择、Usage、失败阶段及可选 Logfire 外链。
- 无模型密钥时仍可浏览页面、Agent 目录、Skill 目录、示例数据和健康状态；运行请求会返回安全的
  `model_not_configured` 错误。

`message` 必填且去除首尾空白后不能空，当前没有应用层长度上限；后端 API 的 `document_text` 是可选
字符串，可以来自 Markdown、OCR/文档解析结果或 JSON 样式文本，也可以省略、为 `null` 或为空。当前
页面会把省略、空字符串和纯空白归一化为 `null`。系统始终按字符串处理材料，不要求或解析 JSON。
目录测试案例本身仍必须是非空、只读的 UTF-8 文本。第一版仍不包含文件上传和 OCR，也没有登录、
数据库或生产部署能力。

## 核心运行链路

```mermaid
flowchart LR
    A["message + optional document_text + Thinking"] --> B["Run 1：FetchDecision"]
    B --> C{"route / respond"}
    C -->|respond| D["DirectAnswerResult"]
    C -->|route| E["Python Router：读取 YAML 路由"]
    E -->|unsupported| F["DirectAnswerResult"]
    E -->|supported| G["按需加载唯一业务 Skill"]
    G --> H["Run 2：结构化提取"]
    H --> I["Pydantic + 可选 Python 财务校验"]
    I --> J["Skill 原始业务结果"]
    B -. "SSE / Usage / Trace" .-> K["运行信息"]
    H -. "SSE / Usage / Trace" .-> K
```

这条链路有三个容易混淆的边界：

1. 1 或 2 次 `agent.run()` 是取数 Agent 的条件业务编排，不是三个 Agent 之间的调用关系。
2. Python Router 只读取 `backend/config/fetch-routes.yml`；YAML 是材料类型到 Skill 的唯一业务路由
   source of truth。
3. Skill 与 Tool 保持解耦原则。当前版本只实现 Harness Capability/Skill 加载，没有业务 Tool Registry、
   权限策略或审计执行；未来增加 Tool 时也不能从 Skill 目录自动推导权限，更不维护静态
   Skill→Tool 绑定表。

## 技术与架构

- 后端：FastAPI、PydanticAI 2.21.0、PydanticAI Harness 0.14.0。
- 前端：React、Vite、TypeScript，和后端分离部署；开发服务器将 `/api` 代理到后端。
- 模型：`OpenAIChatModel + DeepSeekProvider`，模型在后端服务启动时确定。
- 能力：Skill/Tool 解耦是边界原则。当前使用 Harness 按需加载 Skill/Capability，尚未注册业务 Tool；
  Tool 注册、Schema、权限和审计是后续 Runtime 扩展边界，不从 Skill 目录推导静态绑定关系。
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
├── examples/fetch-agent/test-cases/
│   ├── catalog.toml         # 稳定 ID、名称、说明、顺序和正文相对路径
│   └── texts/               # 只读 UTF-8 .txt/.md 案例正文
└── docs/                    # API、模型适配和 Skill 文档
```

## 前置条件

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 或 3.13
- Node.js
- pnpm；可以由 Corepack 管理项目声明的 pnpm 版本

## 快速启动

首次启动建议先确认环境：

```powershell
uv --version
node --version
corepack pnpm --version
```

然后在两个独立终端中分别执行后端和前端启动命令。若只想先查看页面与公开目录，可以不配置模型
密钥；若要执行真实取数，再按下一节配置 DeepSeek。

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
健康检查、Skill 和测试案例接口仍可使用，但取数运行接口返回 `model_not_configured`。

## 启动后端

```powershell
Set-Location backend
uv sync --dev
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

默认后端地址为 `http://127.0.0.1:8000`。

启动后可先访问 `http://127.0.0.1:8000/api/health`。其中 `status=ok` 只表示应用启动成功，
`model_configured=true` 才表示真实取数调用已具备模型配置。

## 启动前端

```powershell
Set-Location frontend
corepack enable
corepack pnpm install --frozen-lockfile
corepack pnpm dev --host 127.0.0.1
```

如果环境已经提供可用的 pnpm 命令，也可以直接执行：

```powershell
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1
```

Vite 默认页面地址为 `http://localhost:5173`。如后端不在默认地址，可在前端环境中设置
`VITE_BACKEND_ORIGIN`。

文档命令显式将开发服务器绑定到 `127.0.0.1`。仓库中的裸 `pnpm dev` 脚本会监听 `0.0.0.0`；项目
当前没有鉴权，且 Vite 会把远程客户端的 `/api` 请求代理到本机后端，因此配置真实模型 Key 时不要在
不可信网络直接使用裸命令。确需局域网访问时，应显式评估防火墙、可信网络、访问控制和模型费用风险。
浏览器不需要也不应该直接保存模型密钥。

## 页面与接口入口

| 入口 | 用途 |
| --- | --- |
| `/` | 三个独立 Agent 的首页目录 |
| `/agents/fetch` | 已实现的取数 Agent 页面 |
| `/runs/:runId` | 运行 Trace 页面，`:runId` 替换为真实 UUID |
| `/api/health` | 后端健康状态、模型配置状态、模型名、Skill 数量、存储类型和 SSE 时间参数 |
| `/api/agents` | Agent 产品目录 |
| `/api/agents/fetch/skills` | 取数 Skill 只读目录 |
| `/api/agents/fetch/test-cases` | 测试案例元数据目录，不批量返回长正文 |
| `/api/agents/fetch/test-cases/{case_id}` | 按稳定 ID 获取一个案例的文本正文 |
| `/api/agents/fetch/runs` | 创建取数运行并返回 SSE |
| `/api/runs/{run_id}` | 查询内存中的公开运行记录 |

完整协议见 [API 文档](docs/api.md)，Skill 规则见 [Skill 文档](docs/skills.md)。

## Thinking、Usage 与链路口径

- 后端合同和模型适配保留 `off`、`low`、`high` 三档能力；当前前端只提供“普通思考”(`low`) 和
  “深度思考”(`high`) 两档。
- Thinking 只改变本次请求的模型参数，不切换模型；运行期间不能切换案例或 Thinking。
- 同一次取数请求若进入提取分支，Run 1 和 Run 2 使用相同 Thinking 档位；运行记录同时保留 requested
  和 effective Thinking。
- `run_count` 表示业务代码实际执行的 `agent.run()` 次数，直接回答为 1，结构化提取为 2；
  `model_request_count` 等于 PydanticAI `RunUsage.requests`，表示这些 Run 内实际完成的模型请求总数。
- Token 和请求数来自 PydanticAI `RunUsage`，按阶段计算差值并在全运行汇总。
- SSE 只传输稳定公开事件和安全摘要，不展示模型原始思维链。JSON 临时预览使用累计
  `output.snapshot`，Markdown/Text 使用字符 `output.delta`；两者不写 RunStore。任何最终权威
  `result` 仅由 `run.completed` 携带；`direct_answer.completed` 只是过程状态。
- `run.completed` 与 `run.failed` 权威携带最终 Usage、实际 `run_count`、`model_request_count` 和耗时；
  前端终态会覆盖过程事件形成的临时累计。
- 运行中前端用客户端时钟展示当前阶段、已运行时间和连接活动状态；超过健康接口返回的失活阈值后，
  停止当前流读取并通过 `GET /api/runs/{run_id}` 查询权威终态。记录仍在运行时按健康接口返回的心跳
  间隔轮询，最多继续一个失活窗口；成功恢复后仍由同一个事件 reducer 消费终态。
- 无法恢复终态时显示 `stream_interrupted`，但保留已收到的真实阶段、Usage、`run_id` 和可用链路；用户
  主动停止仍是手动取消，不触发断流恢复。
- 只有事件中的 `trace_available=true` 时，前端才生成 `/runs/:runId` 链路入口；API 层合成的失败 ID
  不会被错误展示为可查询 Run。

## 配置与安全边界

- 模型名称、基础地址、CORS、PydanticAI Agent 重试次数、SSE 心跳/失活时间和 Logfire 模板均通过环境
  变量配置，不把运行配置硬编码到业务代码中。`FETCH_AGENT_RETRIES` 是 `Agent(..., retries=...)` 的
  参数；`SSE_HEARTBEAT_INTERVAL_MS` 与 `SSE_STALE_AFTER_MS` 分别控制空闲心跳和前端失活判定。
- 模型供应商自身的上下文窗口、输出上限、超时和费用约束仍然存在，但当前应用不再把它们包装成一套
  自定义请求/Token 资源限额或自定义错误码。
- 真实 API Key 只能来自后端进程环境或被 Git 忽略的 `backend/.env`，不能提交到仓库，也不能下发到
  前端。
- 内置 Run Trace 不保存完整 Prompt、原始 `message`/`document_text`、Skill 正文、模型 raw output 或
  reasoning。业务结果通过 SSE 返回给本次调用方是预期行为，平台 Usage/Trace 与业务结果保持分离。
- Logfire 为可选增强能力；未配置或导出失败时，取数主流程和内置链路仍应独立工作。
- ConversationStore 和 RunStore 当前为进程内实现。接口边界已保留，但第一版不引入数据库、JSON 文件
  并发写入或跨进程恢复复杂度。

## 验证命令

后端：

```powershell
Set-Location backend
uv run pytest -q
uv run ruff check app tests
uv run pyright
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

### 2026-08-02 通用流式输出最终验证基线

- 后端：Pytest 466/466 通过，Ruff 通过，Pyright 严格检查为 0 错误、0 警告。
- 前端：Vitest 237/237 通过，ESLint、TypeScript 类型检查和 Vite 生产构建通过。
- 健康接口返回 `status=ok`、`model_configured=true`、模型 `deepseek-v4-flash`、内存存储模式，以及
  `heartbeat_interval_ms=5000`、`stale_after_ms=20000`。
- 按计划只执行一次资产负债表真实 DeepSeek 请求：Run ID
  `82ef1566-db3d-4ae3-b0c1-4da6028641d1`，14,541 字符案例，普通思考 `low`；实际 2 Run、6 次模型请求、
  164,742 Token，约 190.60 秒返回 `result_format=json`。最终业务结果顶层为 `status` 与 `data`，证明
  通用 `dict[str, Any]` 最终对象可正常通过 PydanticAI 校验和 FastAPI 序列化。
- 同一 SSE 共收到 4,187 个累计 `output.snapshot` 和 22 次注释心跳，首字节约 17.1ms；没有发送
  `output.delta`，符合 JSON 路由合同。
- `GET /api/runs/{run_id}` 返回 completed，记录中的 Usage、`duration_ms`、Run 数和模型请求数与终态
  一致；RunStore 仅保存 15 个阶段/终态事件，没有保存任何 `output.snapshot` 或 `output.delta`。
- 自动化测试确认前端对 JSON 快照执行替换、对 Markdown/Text 增量执行追加，失败时保留并标记未完成
  预览，成功终态覆盖所有临时内容；运行信息和执行过程折叠逻辑保持有效。

以上是当前工作树和本机 DeepSeek 配置的验证快照，不替代部署环境验证。真实密钥值没有写入 README、
运行日志或受 Git 管理文件。

### 2026-08-02 DeepSeek 改造前历史联调

以下记录发生在条件 Run/直接回答改造之前，只作为旧两阶段提取链路的历史证据，不能冒充当前实现的
真实模型验证。当时在本机通过被 Git 忽略的 `backend/.env` 配置 DeepSeek，并使用 42 字符 synthetic
经营材料完成联调：

- 模型：`deepseek-v4-flash`，Thinking requested/effective 均为 `medium`。
- Intent：`other`；Python Router 选择 `other-material-handling`。
- 旧链路执行 2 次 `agent.run()`，共完成 4 次模型请求。
- Usage：input 5,960、output 1,089、total 7,049、cache read 2,048 Token。
- 总耗时 11.80 秒，返回当时版本的 `other_material` 说明对象，运行终态为 completed。
- 内置链路页已人工确认包含 Run 1、Run 2、Skill、Usage 和当时版本的旧链路阶段信息。

该历史证据只用于说明旧链路曾经可调用模型；当前 `FetchDecision`、1 Run 直接回答、可空材料正文、
终态指标覆盖、立即首心跳、配置化空闲心跳和断流终态恢复合同，均以本节前面的最终验证基线为准。

## 文档导航

| 文档 | 内容 |
| --- | --- |
| [HTTP 与 SSE API](docs/api.md) | Endpoint、请求/响应、SSE 事件、错误和 Trace 合同 |
| [模型适配说明](docs/model-adapter.md) | DeepSeek/PydanticAI 配置、Thinking、重试和连通性检查 |
| [Skill 说明](docs/skills.md) | Skill 标准化、只读扫描、YAML 路由和 Skill/Tool 边界 |
| [初始历史设计](docs/superpowers/specs/2026-07-31-xindai-agent-demo-design.md) | 项目起步时的设计快照，可能保留旧输入与旧界面口径 |
| [初始历史实施计划](docs/superpowers/plans/2026-07-31-xindai-agent-demo.md) | 从空仓库起步的历史任务拆分，不作为当前接口合同 |

面向产品、架构和后续扩展的中文详细项目说明书是本次交付的仓库外工作区文档，不属于可移植的仓库
内容；其位置由交付说明单独给出。当前合同以本 README、`docs/api.md`、`docs/model-adapter.md`、
`docs/skills.md` 和该外部说明书为准；`docs/superpowers` 下的文件不随本次重构改写。

## Demo 限制

- Conversation 和 Run 数据只在内存中，后端重启后清空，不构成持久会话。
- 当前没有数据库、跨进程状态恢复或生产级高可用保证。
- 当前没有 OCR、文件上传、用户鉴权、租户隔离或生产部署方案；调用方可以不提供材料正文，但系统不会
  代替调用方执行文件解析。
- 分析 Agent 和报告 Agent 尚未实现，不能通过取数内部的条件 Run 推断其业务流程。
- 前端只展示稳定事件、摘要、Usage、结果和公开 Trace 元数据，不承诺也不展示模型原始思维链。
- 日志和 Trace 边界不应包含原始 `message`/`document_text`、Skill 正文、模型 raw output 或敏感配置。

## 后续扩展原则

- 分析 Agent 和报告 Agent 各自实现独立 Runner、输入输出模型、Skill 目录和页面，不继承取数 Agent 的
  条件 Run 假设。
- 将内存 Store 替换为数据库或分布式实现时，保持 API 与 Runner 依赖 Store 接口，不让持久化细节进入
  业务编排。
- 增加 Tool 时先在 Runtime 侧完成注册、Schema、权限和审计，再由需要它的 Agent 在运行上下文中开放；
  不从 Skill 文件名自动推导执行权限。
- 增加材料类型时只需补 Skill 与 YAML 路由中的 `output_mode`，由启动校验检查 Skill 引用与输出模式；
  不新增 Python 业务结果模型或 validator，也不在 Runner 中追加散落的业务 `if/else`。
