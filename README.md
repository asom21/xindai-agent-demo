# 信贷 Agent Demo

这是一个面向信贷材料处理的 Agent Runtime 演示项目。产品层有取数、分析、报告三个独立 Agent 入口，
当前只实现取数 Agent；分析 Agent 和报告 Agent 标记为 coming soon，不构成固定的 Agent-to-Agent 流水线。

当前技术栈为 FastAPI、PydanticAI 2.21.0、PydanticAI Harness 0.14.0、React、Vite 和 TypeScript。
运行状态、会话和 Trace 索引仍保存在进程内内存，适合本地演示和方案验证，不等同于生产平台。

## 当前取数链路

成功请求固定执行 2 次 `agent.run()`；Run1 输出非法时可能在第一次 Run 后失败：

1. Run1 使用 `Agent[None, str]` 做材料分类。意图 Skill 正文直接作为 Agent instructions 注入，
   Run1 不暴露或调用 `load_capability`，也不配置输出重试。模型请求单独启用 DeepSeek JSON Output，
   只约束响应为 JSON object，不把 Run1 改回 Pydantic 结构化输出。
2. 模型只输出 `document_type + tag` 裸 JSON。Python 使用标准 JSON 解析器检查字段集合、字符串类型和
   `document_type` 稳定 ID 格式，再包装为 `route + intent`，不维护材料类型枚举。
3. 普通聊天、缺少材料和无法识别文本不再直接回复，统一分类为 `other` 并进入 Run2。
4. Run2 接收 Run1 原始 JSON 和原始材料。一个通用字符串 Agent 看到全部启用业务 Skill 的 ID 与
   description，并按需调用 `load_capability` 加载 0 或 1 个业务 Skill。
5. 没有匹配 Skill 时，Run2 返回“已识别但暂不支持”的自然语言结果；加载多个业务 Skill 时运行失败，
   不会并行执行多套业务规则。

正常业务提取通常是 2 Run、约 3 次模型请求：Run1 一次，Run2 选择 Capability 一次，加载后生成结果
一次。已识别但没有业务 Skill 时通常是 2 Run、约 2 次模型请求。最终统计以 `RunUsage.requests` 为准，
不能用 Run 数替代模型请求数。

## 动态 Skill 目录

取数 Agent 采用“内置只读基线 + 在线运行目录”两层结构：

```text
backend/skills/fetch/{skill_id}/SKILL.md        # 随代码发布的基线
backend/agent-skills/fetch/{skill_id}/SKILL.md  # Git 忽略的在线目录
```

每个 `SKILL.md` 的 frontmatter 维护稳定 ID、description、role 和 enabled。意图 Skill 自己维护材料类型
列表与分类规则；业务 Skill 的 description 必须明确写出适用的材料类型，正文保存完整业务处理规则。
Python 不维护材料类型到业务 Skill 的映射，也没有全局业务输出模式配置。

`SkillWorkspace` 提供请求级热更新，并为每个请求取得不可变快照。目录内容变化后，下一次请求重新构造 `SkillRegistry`、
Harness `Skills` 和 Agent；已经开始的请求继续使用原快照。在线新增一个业务类型的标准路径是：修改意图
Skill 的类型目录，再新增一个启用的业务 `SKILL.md`，不需要修改 Python 或路由配置。

每次构造快照前，Workspace 会把活动目录缺失的内置 Skill 增量补齐。已有同 ID 内容、在线新增 Skill 和
停用状态始终以活动目录为准，不会被内置版本覆盖；所有缺失项先在候选目录中合并并整体验证，再原子替换。
内置 Skill 如需退出选择范围应设为停用，自定义 Skill 才允许删除。

两层目录分别由 `FETCH_BUILTIN_SKILLS_DIR` 和 `FETCH_ACTIVE_SKILLS_DIR` 配置。相对路径以 `backend`
目录为基准，绝对路径直接使用。启动时要求内置目录存在，活动目录可以自动初始化；两者不能相同，也不能
互相嵌套。Skill 角色只认 frontmatter 的 `metadata.role/enabled`，不会再根据 Skill ID 推断。

Skill/Tool 解耦：Skill 提供 instructions，Tool 由 Runtime 单独注册、授权和审计。项目不存在从 Skill
正文自动授予 Tool 权限的机制。

## 输出与前端

Run2 统一输出原始字符串，不使用 Pydantic 业务 Schema 校验字段，也不配置输出重试。SSE 只发送
`output.delta` 文本增量；`run.completed.data.result` 是权威原始字符串，`result_format` 固定为 `text`。
Run2 不携带 JSON Output 参数。模型以 `finish_reason=length` 结束时仍保留已经生成的原始字符串并成功终止，
同时在 `run.completed.data.warnings` 返回 `model_output_truncated`，不会自动重试或擅自补全。

前端在成功终态后尝试 `JSON.parse`：合法 JSON 字符串使用格式化、折叠和复制组件；解析失败则按
Markdown/普通文本展示原内容。JSON 解析失败只是显示分支，不会把成功运行改成失败。

Run1 JSON 通过 `decision.completed.data.decision` 完整发送，在取数页、在线调试页和链路页展示。
页面不展示模型原始思维链。取数页采用约 900px 的单列工作区，只保留一个执行过程面板；链路入口位于
面板标题栏，完整 Token、耗时和模型信息仍可在链路页查看。输入器内的“深度思考”开关关闭时发送 `low`，
开启时发送 `high`。执行过程只滚动自己的列表，不推动整页；长用户消息展开后在气泡内换行，完整正文仍可
通过聊天区纵向滚动查看。Agent JSON 代码块和 Markdown 表格保留局部横向滚动。

每次 `agent.run()` 前都会先发送 `stage.started`，因此即使模型尚未输出 Thinking 或首个 Token，页面也会
立即显示“意图识别中”或“结构化提取中”。`model.request.completed` 只表示一次模型请求已经结束，不用于
虚构进行中的 Token 或百分比进度。

## 目录

```text
backend/
├── app/agents/fetch/       # FetchDecision 与两 Run 编排
├── app/runtime/            # 模型、Skill 快照、事件翻译
├── app/api/                # 公开接口与在线 Skill 管理接口
├── skills/fetch/           # 十三个内置 Skill 基线
└── tests/
frontend/
├── src/features/fetch-agent/
├── src/features/skill-ops/
├── src/pages/
└── src/styles/
docs/
├── api.md
├── skills.md
└── model-adapter.md
examples/fetch-agent/test-cases/  # 四个页面测试案例
```

## 页面与接口

- `/`：三个独立 Agent 入口。
- `/agents/fetch`：取数 Agent 主页面。
- `/ops/skills`：在线 Skill 配置与草稿调试。
- `/runs/:runId`：运行链路与计量信息。
- `/api/health`：模型配置、Skill 数和流式健康参数。
- `/api/agents/fetch/runs`：取数 SSE 入口。
- `/api/runs/{run_id}`：断线后的终态查询。

取数页从 `examples/fetch-agent/test-cases/catalog.toml` 动态读取案例目录，当前提供资产负债表、身份证、
营业执照和电子发票（普通发票）四项。案例正文按选择加载并填入可编辑输入框，后端不会把它们隐式拼接到请求。

## 本地运行

所有命令块都从仓库根目录执行。后端和前端需要两个独立新终端。

先准备后端依赖：

```powershell
cd backend
uv sync --dev
Copy-Item .env.example .env
```

在 `backend/.env` 中配置模型密钥。不要把真实密钥提交到仓库。

后端终端：

```powershell
cd backend
uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

前端终端：

```powershell
cd frontend
pnpm install
pnpm dev
```

默认访问地址为 `http://localhost:5173`，后端 OpenAPI 为 `http://127.0.0.1:8000/docs`。

## 验证命令

后端：

```powershell
cd backend
uv run pytest -q
uv run ruff check app tests
uv run pyright
```

前端：

```powershell
cd frontend
pnpm test
pnpm test:run
pnpm lint
pnpm typecheck
pnpm build
```

## 配置边界

主要环境变量见 `backend/.env.example`：模型 Key、base URL、模型名、CORS、Skill 目录、Tool 重试、HTTP
重试和 SSE 心跳参数。Run1 与 Run2 都没有输出重试配置项。

当前明确不包含：数据库持久化、登录鉴权、多租户、生产级权限策略、分布式锁、高可用、文件上传/OCR
服务、Durable Execution、完整发布审批和版本回滚。在线管理接口第一版只应在本机或受控内网使用。
