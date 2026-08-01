# 模型适配与配置

## 当前实现

本项目只实现一套实际 Runtime：

```text
Settings
  -> AsyncOpenAI(base_url=DEEPSEEK_BASE_URL)
  -> DeepSeekProvider(openai_client=client)
  -> OpenAIChatModel(DEEPSEEK_MODEL, provider=provider)
```

`backend/app/runtime/model.py` 使用 `OpenAIChatModel + DeepSeekProvider`。`AsyncOpenAI` 允许配置
OpenAI-compatible base URL，同时仍由 `DeepSeekProvider.model_profile()` 保留 DeepSeek 模型 profile，
用于判断 Thinking 支持情况。模型适配不写在业务 Agent、Skill 或路由配置中。

DeepSeek 的 OpenAI-compatible 默认地址是：

```text
https://api.deepseek.com
```

DeepSeek 官方还提供 Anthropic-compatible 地址说明：

```text
https://api.deepseek.com/anthropic
```

后一个地址只用于说明协议兼容边界。本项目不实现第二套 Anthropic adapter，也不会根据请求在
OpenAI 和 Anthropic 客户端之间动态切换。

## 模型选择

- 默认模型：`deepseek-v4-flash`。
- 可配置替代模型：`deepseek-v4-pro`。
- 后端在启动时读取 `DEEPSEEK_MODEL` 并构造模型、Agent 与 Skill 快照；服务运行期间模型固定。
- 前端不能在运行中切换模型。修改模型后需要重启后端，由 `/api/health` 和 `/api/agents` 返回新的
  启动模型名。

替代模型是否对当前账户可用，以 DeepSeek 服务端返回为准；文档中的可配置名称不是可用性承诺。

## Thinking 四档

前端提交 `thinking_level`，后端通过 `ModelSettings` 将同一个设置传入本次取数的两次
`agent.run()`。它只改变本次运行参数，不切换模型。

| 请求档位 | 当前 `ModelSettings` 映射 |
| --- | --- |
| `off` | `ModelSettings(thinking=False)` |
| `low` | `ModelSettings(thinking="low")` |
| `medium` | `ModelSettings(thinking="medium")` |
| `high` | `ModelSettings(thinking="high")` |

`effective_thinking` 还会结合 DeepSeek profile：模型不支持 Thinking 时为 `null`；模型声明 Thinking
始终启用且请求为 `off` 时为 `provider_default`；其他受支持情形与请求档位一致。任何档位都不构成
“返回原始推理文本”的承诺，HTTP、SSE、Trace 和浏览器都不得展示原始 CoT。

两次 Run 是业务编排次数；`Usage.requests` 和 `model_request_count` 是模型请求次数。延迟加载 Capability、
重试等都可能使模型请求数不同于 2。

## 环境变量

配置以 `backend/app/core/config.py` 为准。DeepSeek 地址与模型必须经配置进入 Runtime，不能在业务代码
硬编码。`backend/.env` 可从 `.env.example` 复制：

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

字段含义：

| 环境变量 | 用途 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 模型服务密钥；空值等价于未配置 |
| `DEEPSEEK_BASE_URL` | OpenAI-compatible base URL |
| `DEEPSEEK_MODEL` | 服务启动时使用的固定模型名 |
| `LOGFIRE_TOKEN` | 可选 Logfire 配置；空值关闭远程观测 |
| `LOGFIRE_TRACE_URL_TEMPLATE` | 可选公开 Trace URL 模板 |
| `CORS_ORIGINS` | 允许的前端 Origin JSON 数组 |
| `RUN_REQUEST_LIMIT` | 单次取数累计模型请求上限 |
| `RUN_TOTAL_TOKEN_LIMIT` | 单次取数累计 Token 上限 |
| `RUN_OUTPUT_TOKEN_LIMIT` | 单次取数累计输出 Token 上限 |

API key 只从环境变量或本机 `.env` 读取。不要把真实值写进源码、文档、命令历史、测试数据、日志或
提交。应用通过 Pydantic `SecretStr` 保存配置值，公开健康接口不会返回密钥。

## 连接检查

PowerShell 中可以用当前进程的环境变量请求 models endpoint。下面的命令不会输出密钥本身：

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

连接检查与应用使用同一个 `DEEPSEEK_BASE_URL`。环境变量为空时才回退公开默认地址；`TrimEnd('/')`
避免配置值自带尾斜杠时生成双斜杠。命令只把 key 放入 Authorization header，不打印 key。

如果 `DEEPSEEK_API_KEY` 为空，应用仍能启动并提供目录类接口；`POST /api/agents/fetch/runs` 会在建立
SSE 前返回 HTTP 503 和 `model_not_configured`。
