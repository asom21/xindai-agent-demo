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

## Thinking 后端三档与前端两档

后端合同和模型适配保留三档 `thinking_level`，并通过 `ModelSettings` 将同一个设置传入本次取数的
条件 Run。当前前端为降低选择复杂度只暴露两档：“普通思考”提交 `low`，“深度思考”提交
`high`。它们只改变本次运行参数，不切换模型；运行中也不能切换档位。

| 请求档位 | 当前 `ModelSettings` 映射 |
| --- | --- |
| `off` | `ModelSettings(thinking=False)` |
| `low` | `ModelSettings(thinking="low")` |
| `high` | `ModelSettings(thinking="high")` |

`off` 仍是后端公开合同和未来适配能力，不代表当前页面存在对应按钮。每次请求至少执行 Run 1；
如果 Run 1 返回 `route` 并进入 Run 2，同一请求的两个 Run 使用同一档位。

`effective_thinking` 还会结合 DeepSeek profile：模型不支持 Thinking 时为 `null`；模型声明 Thinking
始终启用且请求为 `off` 时为 `provider_default`；其他受支持情形与请求档位一致。任何档位都不构成
“返回原始推理文本”的承诺，HTTP、SSE、Trace 和浏览器都不得展示原始 CoT。

当前取数业务实际执行 1 或 2 次 `agent.run()`；`RunUsage.requests` 和 `model_request_count` 是模型请求
次数。延迟加载 Capability、Agent 重试等都可能使模型请求数不同于 Run 数。

## 为什么使用 `agent.run(event_stream_handler=...)`

当前依赖的 PydanticAI 2.21.0 中，`run_stream()` 的最终输出校验失败不能进入与 `agent.run()` 相同的完整
重试路径。为了同时保留“最终 JSON 由 PydanticAI 校验并可重试”和“SSE 实时预览”，Runtime 使用
`agent.run(event_stream_handler=...)`：事件处理器从 Tool Output 增量中调用 Pydantic partial validation
生成累计 JSON 快照，或从 TextPart 增量生成 Markdown/Text 字符流；最终结果仍由 `agent.run()` 完成
完整校验与重试。应用没有再写一套 `json.loads` 最终校验器。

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
FETCH_AGENT_RETRIES=2
SSE_HEARTBEAT_INTERVAL_MS=5000
SSE_STALE_AFTER_MS=20000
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
| `FETCH_AGENT_RETRIES` | PydanticAI `Agent(..., retries=...)` 的非负整数参数，默认 2；意图 Agent 与各业务提取 Agent 使用同一启动配置 |
| `SSE_HEARTBEAT_INTERVAL_MS` | SSE 空闲注释心跳间隔，正整数毫秒，默认 5000；连接建立后仍会立即发送首心跳 |
| `SSE_STALE_AFTER_MS` | 前端连续未收到任何 SSE 字节后进入运行记录确认的阈值，正整数毫秒，默认 20000 |

当前应用没有额外的消息长度、累计模型请求数、累计 Token 或累计输出 Token 配置，也不会把供应商失败
包装成应用自定义资源上限错误。模型供应商和底层客户端自身仍有上下文窗口、最大输出、连接/读取超时、
速率限制和费用约束；这些限制以实际模型、账户、网关和 SDK 配置为准，不能因为应用未重复实现就视为
不存在。

`FETCH_AGENT_RETRIES` 只控制 PydanticAI Agent 的重试行为，不保证总模型请求数固定。一次
`agent.run()` 还可能因为延迟加载 Capability 等框架行为产生多次模型请求，因此监控与计费应读取最终
`RunUsage.requests`，不能用重试配置或业务 Run 数估算。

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
