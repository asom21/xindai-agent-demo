# 模型适配与配置

## 当前实现

```text
Settings
  -> AsyncOpenAI(base_url=DEEPSEEK_BASE_URL)
  -> DeepSeekProvider(openai_client=client)
  -> OpenAIChatModel(DEEPSEEK_MODEL, provider=provider)
```

`backend/app/runtime/model.py` 使用 `OpenAIChatModel + DeepSeekProvider`。`AsyncOpenAI` 提供
OpenAI-compatible 传输，`DeepSeekProvider.model_profile()` 保留 DeepSeek 的 Thinking 能力描述。模型
配置不写入业务 Skill。Run1 单独使用 DeepSeek JSON Output；Run2 保持普通字符串输出。

默认 OpenAI-compatible 地址：

```text
https://api.deepseek.com
```

DeepSeek 也公开 Anthropic-compatible 地址：

```text
https://api.deepseek.com/anthropic
```

本项目不实现第二套 Anthropic adapter，也不会在请求中动态切换协议。

## 模型与 Thinking

- 默认模型：`deepseek-v4-flash`。
- 可配置替代模型：`deepseek-v4-pro`。
- 模型在后端启动时确定；前端不能在运行中切换模型。
- 修改模型配置后需要重启后端，`/api/health` 和 `/api/agents` 会返回新的模型名。

后端公开 `off`、`low`、`high` 三档 `thinking_level`，通过 `ModelSettings` 传入本次请求的每个 Run：

| 请求值 | ModelSettings |
| --- | --- |
| `off` | `ModelSettings(thinking=False)` |
| `low` | `ModelSettings(thinking="low")` |
| `high` | `ModelSettings(thinking="high")` |

前端只提供一个“深度思考”开关：关闭发送 `low`，开启发送 `high`，多轮对话保留选择，运行期间不能
切换。`effective_thinking` 会结合模型 profile 返回实际档位或 `provider_default`。任何档位都不表示
公开原始思维链。

## Run1 与 Run2 输出

Run1 使用 `Agent[None, str]`。意图 Skill 正文直接作为 instructions 注入，不暴露 `load_capability`，
模型输出按普通字符串接收。Runtime 只接受包含 `document_type` 和 `tag` 的完整裸 JSON；标准 JSON 解析、
字段集合、字符串类型或稳定 ID 格式校验失败时，Run1 直接失败，不发起输出修正请求。

Run1 的 `ModelSettings` 通过 `extra_body` 传入
`response_format={"type": "json_object"}`。这只是 DeepSeek 的传输层 JSON Output 约束，不使用
`PromptedOutput` 或 Pydantic 业务输出模型，也不会替代 Python 的严格合同校验。Run2 的 `ModelSettings`
不携带 `response_format`，继续兼容 JSON、Markdown 和普通文本。

Run2 使用一个
`Agent[None, str]`，通过 Harness `Skills` 暴露全部启用业务 Skill。模型调用 `load_capability` 时走框架
Tool Output，加载正文后再发起模型请求生成字符串。

Run2 固定 `output=0`，没有可配置的输出重试，也不声明 JSON Pydantic 业务模型。无论业务 Skill 生成 JSON、
Markdown 还是普通文本，Runtime 都原样返回字符串并发送 `output.delta`。合法 JSON 仅由前端在成功终态
后解析和格式化；解析失败不改变运行状态。

Run1 以 `finish_reason=length` 结束时返回 `intent_output_truncated`，不尝试解析残缺分类。Run2 以
`finish_reason=length` 结束时保留原始字符串并成功完成，同时在终态返回 `model_output_truncated` 警告；
平台不重试、不修复，也不把警告改成运行失败。

一次正常提取通常执行两次 `agent.run()`，但 Capability 加载会让 Run2 包含两次模型请求。因此
`run_count` 与 `RunUsage.requests` 是不同指标，计费和观测应以后者为准。

## 环境变量

配置以 `backend/app/core/config.py` 为准。`backend/.env` 可从 `.env.example` 复制：

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
LOGFIRE_TOKEN=
LOGFIRE_TRACE_URL_TEMPLATE=
CORS_ORIGINS=["http://localhost:5173"]
FETCH_TOOL_RETRIES=0
FETCH_BUILTIN_SKILLS_DIR=skills/fetch
FETCH_ACTIVE_SKILLS_DIR=agent-skills/fetch
DEEPSEEK_HTTP_MAX_RETRIES=1
SSE_HEARTBEAT_INTERVAL_MS=5000
SSE_STALE_AFTER_MS=20000
```

| 环境变量 | 用途 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 模型服务密钥；空值等价于未配置 |
| `DEEPSEEK_BASE_URL` | OpenAI-compatible base URL |
| `DEEPSEEK_MODEL` | 服务启动时使用的固定模型名 |
| `LOGFIRE_TOKEN` | 可选 Logfire 配置；空值关闭远程观测 |
| `LOGFIRE_TRACE_URL_TEMPLATE` | 可选 Trace URL 模板 |
| `CORS_ORIGINS` | 允许的前端 Origin JSON 数组 |
| `FETCH_TOOL_RETRIES` | PydanticAI Tool 调用重试次数，主要影响 Capability 加载 |
| `FETCH_BUILTIN_SKILLS_DIR` | 内置 Skill 基线路径；相对路径以 `backend` 为基准 |
| `FETCH_ACTIVE_SKILLS_DIR` | 在线活动 Skill 路径；相对路径以 `backend` 为基准 |
| `DEEPSEEK_HTTP_MAX_RETRIES` | `AsyncOpenAI` 传输层重试次数，不等于业务 Run 或输出重试 |
| `SSE_HEARTBEAT_INTERVAL_MS` | SSE 空闲注释心跳间隔 |
| `SSE_STALE_AFTER_MS` | 前端转入运行记录确认前的无字节阈值 |

当前应用没有额外的请求数、累计 Token、累计输出 Token 或消息长度上限配置。供应商上下文窗口、
输出上限、超时、限流和费用约束仍然存在，以实际模型、账户、网关和 SDK 配置为准。

上游 `ModelHTTPError` 按状态码映射为鉴权失败、请求超时、限流、服务不可用或请求被拒绝。内容过滤、
不完整 Tool Call、无效模型响应和其他模型 API 异常分别映射为稳定公开错误码。日志仅记录阶段、模型名、
错误类别、HTTP 状态码、安全的 `retry-after` 和 `finish_reason`，不写材料正文、响应 body、认证头或完整
异常字符串。本次改造不新增业务超时或自动重试。

API key 只从环境变量或本机 `.env` 读取。不要把真实值写入源码、文档、命令历史、测试数据或日志。

## 连接检查

PowerShell 可以使用当前进程环境变量访问 models endpoint，命令不会打印密钥：

```powershell
$baseUrl = if ($env:DEEPSEEK_BASE_URL) {
  ($env:DEEPSEEK_BASE_URL).TrimEnd('/')
} else {
  'https://api.deepseek.com'
}
$headers = @{ Authorization = "Bearer $env:DEEPSEEK_API_KEY" }
Invoke-RestMethod -Method Get -Uri "$baseUrl/models" -Headers $headers |
  Select-Object -ExpandProperty data
```

若 `DEEPSEEK_API_KEY` 为空，应用仍可启动并提供目录接口；运行接口会返回 HTTP 503 和
`model_not_configured`。
