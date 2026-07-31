# 信贷 Agent Demo 设计规格

## 1. 文档目的

本文定义 `G:\idea\xindai-agent-demo` 第一版的产品范围、技术架构、取数 Agent 执行链路、Skill 标准、前端交互、模型接入、运行观测、错误处理和验收标准。

第一版是本地可运行 Demo，不是生产系统。它需要完整验证 PydanticAI 与 PydanticAI Harness 的核心能力，但不提前建设登录、租户、数据库、容器部署或通用工作流平台。

## 2. 已确认的核心决策

1. 项目采用前后端分离结构，位于 `G:\idea\xindai-agent-demo`。
2. 后端使用 Python、FastAPI、PydanticAI 2.21.0 和 PydanticAI Harness 0.14.0。
3. 前端参考 `bw-agent-demo` 的 React、Vite、Feature 分区和流式事件解析方式，但只保留本项目需要的能力。
4. 首页展示取数、分析、报告三个独立 Agent 卡片，不使用三个页签切换。
5. 第一版只实现取数 Agent；分析 Agent 和报告 Agent 仅展示独立占位，不复用或预设取数 Agent 的两次 Run 流程。
6. 取数 Agent 固定采用一个逻辑 Agent、两个 `agent.run()` 的执行方式。
7. 模型在服务启动时固定为一个 DeepSeek 模型实例，默认模型为 `deepseek-v4-flash`，运行中不切换模型。
8. 前端提供 `关闭 / 低 / 中 / 高` 思考深度切换，同一档位同时应用于 Run 1 和 Run 2。
9. 输入仅支持已经完成 OCR 或文档解析的结构化 JSON；第一版不实现 PDF、图片上传和 OCR。
10. 前端保留自由文本输入；每次发送都将自由文本和左侧当前 JSON 一起提交，并重新执行完整的两次 Run。
11. 会话和运行记录只保存在内存，服务重启后清空，但通过 Store 接口保留未来持久化扩展点。
12. 运行过程通过 SSE 实时反馈，过程面板可折叠；最终取数结果不混入 Token、Trace URL 等平台元数据。
13. 平台提供内置链路页面，并可选接入 Logfire。Logfire 故障不能影响取数主流程。
14. Skill 只读展示，不提供新增、修改、删除、启停或发布界面。
15. 项目初始化本地 Git，暂不配置远程。

## 3. 范围边界

### 3.1 第一版包含

- 三个独立 Agent 卡片首页。
- 可实际使用的取数 Agent 对话页。
- 左侧 JSON 测试数据编辑、格式化、重置和载入示例。
- 右侧自由文本对话、思考深度切换、SSE 运行反馈和结构化结果展示。
- 标准化 Skill 目录、Skill 抽屉和类型路由。
- 取数 Agent 两次 Run 主链路。
- Pydantic 结构化输出和简单 Python 财务校验。
- 分阶段 Token、模型请求数、耗时、异常和 Trace。
- 内置链路页和可选 Logfire 跳转。
- 模型适配文档、启动文档和自动化测试。

### 3.2 第一版不包含

- 分析 Agent 和报告 Agent 的业务实现。
- Agent 之间调用、固定取数分析报告流水线或自动多 Agent 编排。
- 可视化工作流、低代码流程编辑器或通用规则引擎。
- PDF、图片上传、OCR、对象存储或文件管理。
- 登录、用户、租户、权限和审批体系。
- 数据库、跨进程会话、服务重启恢复或多实例部署。
- Docker、Nginx、Kubernetes 和生产部署配置。
- 前端 Skill 编辑、模型管理或运维管理后台。
- 模型运行中切换。
- 原始思维链展示。

## 4. 总体架构

系统采用一个 FastAPI 后端进程和一个 React 前端应用。

```text
React Frontend
    │
    ├── Agent 首页
    ├── 取数对话页
    └── Run 链路页
    │
    ▼
FastAPI API
    │
    ├── AgentRegistry
    │     ├── fetch -> FetchAgentRunner
    │     ├── analysis -> not_implemented
    │     └── report -> not_implemented
    │
    ├── PydanticAI Runtime
    ├── PydanticAI Harness Skills
    ├── InMemoryConversationStore
    ├── InMemoryRunStore
    └── Logfire / OpenTelemetry（可选）
```

平台公共层只统一以下内容：

- HTTP、SSE 和错误协议。
- 模型创建和思考深度映射。
- Agent 注册与状态发现。
- Skill 扫描和只读目录。
- Usage、运行事件和 Trace。
- 内存会话与运行记录接口。

不同 Agent 的业务链路由各自 Runner 实现。平台不定义统一的两次 Run、Skill 路由或报告生成流程。

## 5. 后端模块边界

```text
backend/
├── pyproject.toml
├── uv.lock
├── .env.example
├── app/
│   ├── main.py
│   ├── api/
│   ├── core/
│   ├── agents/
│   │   ├── registry.py
│   │   ├── contracts.py
│   │   └── fetch/
│   ├── runtime/
│   ├── skills/
│   ├── observability/
│   └── stores/
├── skills/
│   └── fetch/
└── tests/
```

边界要求：

- `api` 只处理传输协议，不包含两次 Run 业务逻辑。
- `agents/fetch` 只包含取数 Agent 的请求模型、Router、Runner、输出模型和校验器。
- `runtime` 封装 PydanticAI 模型创建、Thinking、Usage 和 Harness Skills 装配。
- `observability` 将框架事件转换为稳定的公开运行事件。
- `stores` 只提供内存实现和简洁接口，不引入 Repository、Unit of Work 等额外层次。
- `skills/fetch` 是独立 Skill 库，由 Harness 扫描。

Runner 只需要满足一个薄接口：接收统一运行请求和事件接收器，返回业务结果。分析和报告以后可以实现不同 Runner，不需要继承取数 Runner。

## 6. 取数 Agent 两次 Run 链路

### 6.1 请求输入

每次请求包含：

- 可选 `conversation_id`。
- 用户自由文本 `message`。
- 当前结构化文档 `document_payload`。
- 当前思考深度 `thinking_level`。

左侧 JSON 是当前会话的文档上下文。每次发送都使用最新 JSON，并完整执行 Run 1 和 Run 2。

### 6.2 Run 1：意图识别

Run 1 使用：

- 固定的 DeepSeek 模型实例。
- 前端选择的 Thinking 档位。
- Harness `Skills` 中的 `document-type-routing`。
- Pydantic `IntentResult` 输出类型。
- 用户自由文本和结构化文档 JSON。
- 共享 `RunUsage` 与 `UsageLimits`。

Run 1 不装配任何业务取数 Skill，不允许模型返回 Skill 路径、任意 Capability ID 或 Tool ID。它只返回受控材料类型和置信信息。

### 6.3 Python Router

Router 从配置文件读取材料类型与业务 Skill 的映射，并验证 Run 1 返回值是否属于受控枚举。

```yaml
intent_skill: document-type-routing
routes:
  Balance_Sheet: balance-sheet-extraction
  Cash_Flow_Statement: cash-flow-statement-extraction
  Income_Statement: income-statement-extraction
  Bank_Statement: account-statement-extraction
  Alipay_Statement: account-statement-extraction
  WeChatPay_Statement: account-statement-extraction
  other: other-material-handling
```

发票、身份证、营业执照、火车票等已能识别但尚无业务 Skill 的类型，返回明确的 `unsupported_material_type`，不执行 Run 2，也不能错误降级为 `other`。

### 6.4 Run 2：业务取数

Run 2 使用：

- 与 Run 1 相同的固定模型实例。
- 与 Run 1 相同的 Thinking 档位。
- 当前路由唯一选中的 Harness Skill。
- 当前 Skill 对应的 Pydantic 输出模型。
- 共享 `RunUsage` 与 `UsageLimits`。

Run 2 不看到其他业务 Skill。Skill 加载、模型请求和输出验证进入同一个请求 Trace。

### 6.5 固定结果校验

Run 2 的 Pydantic 输出完成后，直接调用对应 Python 校验函数：

- 资产负债表执行资产、负债和所有者权益平衡校验。
- 利润表执行利润逐级勾稽校验。
- 现金流量表执行现金流逐级勾稽校验。
- 流水和 other 只执行各自必要的结构校验。

校验器不是模型 Tool，不建设通用规则引擎。模型输出可被保留，但校验异常必须体现在业务结果状态中。

## 7. Skill 标准化

### 7.1 目录和稳定 ID

```text
backend/skills/fetch/
├── document-type-routing/SKILL.md
├── balance-sheet-extraction/SKILL.md
├── cash-flow-statement-extraction/SKILL.md
├── income-statement-extraction/SKILL.md
├── account-statement-extraction/SKILL.md
└── other-material-handling/SKILL.md
```

原文件映射：

| 原文件 | 新 Skill ID |
| --- | --- |
| `skill-01-info.md` | `document-type-routing` |
| `skill-02-Balance_Sheet.md` | `balance-sheet-extraction` |
| `skill-03-Cash_Flow_Statement.md` | `cash-flow-statement-extraction` |
| `skill-04-Income_Statement.md` | `income-statement-extraction` |
| 流水长文件名 | `account-statement-extraction` |
| `skill-06-other.md` | `other-material-handling` |

`skill-01-input.md` 不是 Skill，迁移为 `examples/fetch-agent/balance-sheet-input.json`。

### 7.2 SKILL.md 规则

每个 Skill 必须包含 Harness 可识别的 YAML frontmatter：

```markdown
---
name: balance-sheet-extraction
description: 提取资产负债表科目、金额、置信度和坐标，并执行结构化校验。
---
```

迁移要求：

- 保留现有分类、科目、同义词、置信度和勾稽业务流程。
- 移除具体公司、图片路径和测试输入。
- 移除无效 JSON 注释、`0-100`、`|| null`、中文标点和省略号。
- Pydantic 输出模型取代提示词中的大段 JSON 模板。
- 固定科目、行次和同义词作为 Skill 中的声明式业务规则保存，不散落到 Python 条件分支中。
- Skill 不保存密钥，不能执行任意脚本，不能读取 Skill 库之外的文件。

### 7.3 Skill 发现

使用 PydanticAI Harness 0.14.0 原生 `Skills(directory, include=...)`：

- 服务启动时扫描 Skill 库并形成只读快照。
- Run 1 只装配意图 Skill。
- Run 2 只装配 Router 选中的业务 Skill。
- 前端 Skill 抽屉读取同一快照的公开元数据。

第一版不自建 Capability 解析器，也不实现 Skill 热更新。修改 Skill 后重启服务生效。

## 8. 模型和思考深度

### 8.1 模型配置

第一版使用 PydanticAI 原生 `DeepSeekProvider` 与 `OpenAIChatModel`。模型在服务启动时创建一次并复用。

```text
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
LOGFIRE_TOKEN=
LOGFIRE_TRACE_URL_TEMPLATE=
```

真实 API Key 只能放在被 Git 忽略的本地 `.env` 或进程环境变量中。`.env.example` 不包含真实值。

DeepSeek Anthropic 兼容地址在模型适配文档中说明，但第一版 Runtime 只实现 PydanticAI DeepSeek/OpenAI Chat 兼容调用，不维护第二套 Anthropic 协议适配器。

### 8.2 Thinking

前端提供：

- `off`：映射为 `ModelSettings(thinking=False)`。
- `low`：映射为 `ModelSettings(thinking='low')`。
- `medium`：映射为 `ModelSettings(thinking='medium')`。
- `high`：映射为 `ModelSettings(thinking='high')`。

思考深度是单次请求参数，因此使用 PydanticAI 原生的 run-level `model_settings` 传入，不为不同档位重复创建 Agent，也不在运行中切换模型。PydanticAI 的 `Thinking` Capability 可用于固定档位 Agent，但不作为本项目动态按钮的实现方式。

同一请求的 Run 1 和 Run 2 使用同一档位。运行记录保存用户请求档位和框架实际生效档位。模型不因 Thinking 变化而切换。

## 9. API 设计

### 9.1 接口

```text
GET  /api/agents
GET  /api/agents/fetch/skills
GET  /api/examples/fetch/balance-sheet
POST /api/agents/fetch/runs
GET  /api/runs/{run_id}
GET  /api/health
```

`POST /api/agents/fetch/runs` 使用 POST 响应流，前端通过 Fetch API 读取 `text/event-stream`。

### 9.2 请求模型

```json
{
  "conversation_id": "可选内存会话 ID",
  "message": "用户自由文本",
  "document_payload": {},
  "thinking_level": "medium"
}
```

### 9.3 业务结果与平台元数据分离

取数 Agent 最终业务结果只包含对应 Skill 的结构化取数数据，不包含：

- `run_id`。
- 内置链路 URL。
- Logfire URL。
- Token 和耗时。
- 原始运行事件。

`run_id` 通过 `run.started` SSE 事件提供。Token、耗时、思考深度和链路入口由前端运行信息区域展示。Logfire URL 只在 `/api/runs/{run_id}` 链路详情中出现。

## 10. 稳定运行事件

后端将 PydanticAI 流式事件、Harness Capability 加载记录和自定义阶段转换为稳定事件：

```text
run.started
stage.started
intent.completed
skill.selected
capability.loaded
model.request.completed
validation.completed
stage.completed
run.completed
run.failed
```

事件至少包含：

- `event_id`、`run_id` 和时间。
- `stage` 和公开状态。
- 用户可读说明。
- 可选阶段 Usage 增量。
- 可选错误码和安全错误说明。

前端不直接依赖 PydanticAI 内部事件类名。事件中不暴露 API Key、完整系统提示词、完整文档 JSON、Tool 敏感参数或原始思维链。

## 11. Trace 和 Usage

### 11.1 内置链路

每个运行在 `InMemoryRunStore` 中保存：

- 两次 Run 的开始、结束和状态。
- IntentResult 和选中的 Skill ID。
- Capability 加载状态。
- 模型请求数和 Tool 调用数。
- 输入、输出、缓存和总 Token。
- 各阶段耗时。
- Pydantic 输出校验和 Python 业务校验结果。
- 安全错误信息。

`/runs/:runId` 前端页面通过 `/api/runs/{run_id}` 获取数据。服务重启后旧链接失效，符合第一版内存约定。

### 11.2 Logfire

配置 Logfire 后接入 PydanticAI Instrumentation 和 OpenTelemetry：

- Logfire 导出失败不影响主请求。
- 默认不发送完整 Prompt、文档正文、模型回答和敏感参数。
- 运行记录保存 OpenTelemetry `trace_id` 和 `span_id`。
- 可选 `LOGFIRE_TRACE_URL_TEMPLATE` 使用 `{trace_id}` 和 `{span_id}` 占位符生成外部 Trace 链接，避免在代码中写死 Logfire 项目地址。
- 外部 Trace 链接只显示在内置链路页；未配置 URL 模板时不显示外链，内置链路仍完整可用。

### 11.3 Usage

Run 1 和 Run 2 共享一个 `RunUsage` 和一组 `UsageLimits`。阶段 Usage 通过运行前后快照计算，阶段合计必须等于请求总 Usage，缓存 Token 不重复计入总量。

## 12. 前端架构

前端参考 `bw-agent-demo` 的 Feature 分区：

```text
frontend/src/
├── app/
├── api/
├── pages/
│   ├── AgentHomePage.tsx
│   ├── FetchAgentPage.tsx
│   └── RunTracePage.tsx
├── features/
│   ├── agent-home/
│   └── fetch-agent/
│       ├── components/
│       ├── hooks/
│       ├── services/
│       └── types.ts
├── shared/
│   ├── components/
│   └── utils/
└── styles/
```

不引入 `bw-agent-demo` 的 A2UI、Ops、积分、Mini Program、模型管理、图表库和大型 AgentPanel。

技术选型为 React、TypeScript、Vite、React Router、Lucide、轻量 Framer Motion 和 Vitest。样式使用 CSS 变量和按 Feature 所有权拆分的 CSS，不引入大型 UI 框架。

## 13. 前端页面

### 13.1 Agent 首页

- 页面中央展示取数、分析、报告三个独立卡片。
- 取数 Agent 可进入 `/agents/fetch`。
- 分析和报告显示“即将支持”，不提供对话入口。
- 视觉采用简洁、专业、现代银行科技风，使用适量留白、轻渐变、阴影和图标。

### 13.2 取数页面

左侧 JSON 区域提供：

- 载入默认资产负债表测试数据。
- 编辑 JSON。
- 格式化 JSON。
- 重置测试数据。
- 实时 JSON 合法性状态。

右侧对话区域提供：

- 自由文本消息。
- 当前模型名称只读展示。
- `关闭 / 低 / 中 / 高` 思考深度按钮。
- Skill 清单只读抽屉。
- 发送按钮和服务状态。
- 可折叠执行过程。
- 独立结构化结果展示。
- 结果之外的 Token、耗时、Thinking 和链路入口。

执行过程行为：

- 运行中默认展开并跟随最新阶段。
- 成功后自动折叠为 `处理完成 · 2 次 Run · 耗时` 摘要。
- 用户可以重新展开。
- 失败时保持展开并定位失败阶段。
- 最终结果不随过程面板折叠。

### 13.3 Skill 抽屉

展示：

- Skill ID。
- 名称和说明。
- 适用材料类型。
- 启用状态。
- 版本或内容哈希。

不提供编辑、删除、创建、启停和上传能力。

### 13.4 链路页

展示：

- Run 1 和 Run 2 时间线。
- Intent、Skill 选择和 Capability 加载。
- 模型请求、Usage 和耗时。
- Pydantic 与 Python 校验结果。
- 错误阶段。
- 可选 Logfire 链接。

## 14. 内存存储

第一版定义：

- `ConversationStore` 接口与 `InMemoryConversationStore`。
- `RunStore` 接口与 `InMemoryRunStore`。

不实现 JSON 文件和数据库存储。服务重启清空数据，不保证多进程共享。接口只保留未来扩展所需的最小方法，不能提前引入复杂持久化抽象。

## 15. 错误处理

- 非法 JSON：前端阻止发送，后端再次验证并返回结构化错误。
- API Key 未配置：页面和 Skill 目录仍可访问，运行接口返回模型未配置错误。
- Run 1 失败：停止流程，不进入 Router 和 Run 2。
- 未配置材料类型：返回 `unsupported_material_type`，不执行 Run 2。
- Run 2 输出校验失败：使用 PydanticAI 有限重试；超过限制后失败。
- 财务校验异常：保留提取结果并标记校验异常。
- UsageLimit 超限：中止当前运行并返回明确超限原因。
- SSE 连接中断：当前运行终止，用户可重新发送。
- Logfire 故障：只记录本地警告，不影响运行结果。
- 所有外部错误必须转换为安全、可读、可定位的错误码和说明。

## 16. 测试策略

### 16.1 后端

使用 Pytest 和 PydanticAI 测试模型验证：

- Skill frontmatter、扫描和只读目录。
- 类型路由配置和未配置类型。
- Run 1 只加载意图 Skill。
- Run 2 只加载唯一业务 Skill。
- 三种流水类型映射到同一 Skill。
- Thinking 同时应用于两个 Run。
- Pydantic 输出模型。
- 财务校验函数。
- 分阶段 Usage 与总 Usage 一致。
- SSE 正常事件和失败事件顺序。
- API 健康检查、示例数据、Skill 目录、运行和链路接口。
- API Key 不进入响应和日志。

### 16.2 前端

使用 Vitest 验证：

- Agent 卡片状态和路由。
- JSON 载入、格式化、重置和校验。
- Thinking 切换和请求参数。
- SSE 协议解析。
- 过程面板展开、成功折叠和失败保持展开。
- Skill 抽屉只读展示。
- 业务结果与平台元数据分离。
- 链路页正常和运行不存在状态。

### 16.3 真实模型联调

在用户通过环境变量配置 DeepSeek Key 后执行一次真实冒烟测试：

- 使用默认资产负债表 JSON。
- 使用 `deepseek-v4-flash`。
- 验证两次真实模型请求、Skill 选择、结构化输出、Usage 和 Trace。
- 测试完成后扫描工作区，确认真实 Key 没有落盘或进入 Git。

## 17. 文档

项目必须提供：

- 根 `README.md`：环境、安装、启动、测试和页面入口。
- `docs/model-adapter.md`：模型适配、OpenAI/Anthropic 地址说明、项目实际协议、环境变量、Thinking、连通性和常见问题。
- `docs/api.md`：HTTP、SSE、错误码和业务结果边界。
- `docs/skills.md`：Skill 目录、命名、路由、迁移和只读边界。

## 18. 第一版验收标准

1. `uv` 能启动 FastAPI，Node.js 能启动前端。
2. 首页展示三个独立 Agent 卡片，只有取数 Agent 可使用。
3. 取数页能够载入和编辑 `balance-sheet-input.json`。
4. 用户能提交自由文本和当前 JSON。
5. 前端 Thinking 按钮能够切换，并同时影响两个 Run。
6. Run 1 只执行意图 Skill，Router 选择唯一业务 Skill，Run 2 只加载该 Skill。
7. 当前测试数据能够得到结构化取数结果。
8. 运行过程通过 SSE 实时显示，并按约定折叠。
9. 最终结果不包含 Run URL、Logfire URL、Token 或平台 Trace 元数据。
10. Token、耗时、Thinking 和链路入口在结果之外展示。
11. 内置链路页能够查看两个阶段，配置 Logfire 后可跳转外部 Trace。
12. Skill 清单可查看但不可修改。
13. 自动化测试、类型检查和前端构建通过。
14. 真实 API Key 不存在于受 Git 管理文件中。
15. 分析和报告没有被错误设计成取数 Agent 的两次 Run 流程。
