# HTTP 与 SSE API

后端 FastAPI router 的统一前缀是 `/api`。除取数运行外，接口返回 JSON；创建取数运行返回
`text/event-stream`。以下合同以 `backend/app/api/routes.py`、`backend/app/agents/contracts.py`、
`backend/app/agents/fetch/models.py` 和 `backend/app/runtime/events.py` 为准。

## Endpoint 总览

| Method | Path | 用途 |
| --- | --- | --- |
| GET | `/api/health` | 健康状态、模型配置状态、启动模型、Skill 数量、存储类型和 SSE 时间参数 |
| GET | `/api/agents` | 三个独立 Agent 的产品目录 |
| GET | `/api/agents/fetch/skills` | 取数 Agent 的只读 Skill 目录 |
| GET | `/api/agents/fetch/test-cases` | 返回取数 Agent 测试案例元数据目录，不包含正文 |
| GET | `/api/agents/fetch/test-cases/{case_id}` | 返回一个测试案例的文本正文 |
| POST | `/api/agents/fetch/runs` | 创建取数运行，以 SSE 返回过程和业务结果 |
| GET | `/api/runs/{run_id}` | 查询一条内存 Run 的公开 Trace 记录 |

## GET /api/health

无需模型密钥即可调用。

```http
GET /api/health HTTP/1.1
Accept: application/json
```

```json
{
  "status": "ok",
  "model_configured": false,
  "model": "deepseek-v4-flash",
  "skill_count": 6,
  "storage": "memory",
  "streaming": {
    "heartbeat_interval_ms": 5000,
    "stale_after_ms": 20000
  }
}
```

`status=ok` 表示应用和目录已启动，不等价于模型已配置；是否可运行取数由
`model_configured` 表示。`streaming` 是浏览器与服务端共享的传输时间合同：默认空闲心跳为 5 秒，连续
20 秒没有收到任何字节时前端进入权威运行记录确认。健康接口不公开应用自定义输入或 Usage 限额；
模型供应商自身的上下文窗口、输出限制、超时和费用约束仍由供应商/SDK 执行。

## GET /api/agents

```http
GET /api/agents HTTP/1.1
Accept: application/json
```

```json
{
  "model": "deepseek-v4-flash",
  "items": [
    {
      "id": "fetch",
      "name": "取数 Agent",
      "status": "available",
      "route": "/agents/fetch"
    },
    {
      "id": "analysis",
      "name": "分析 Agent",
      "status": "coming_soon",
      "route": null
    },
    {
      "id": "report",
      "name": "报告 Agent",
      "status": "coming_soon",
      "route": null
    }
  ]
}
```

三个条目是独立产品入口，不能按数组顺序解释成固定调用链。

## GET /api/agents/fetch/skills

该接口只返回元数据，不返回 `SKILL.md` 正文，也不提供写方法。`content_hash` 是启动时对当前文件计算的
SHA-256；下面用全零值表示字段形状，实际值会随 Skill 内容变化。

```json
{
  "items": [
    {
      "id": "account-statement-extraction",
      "description": "按原始流水 Skill 合同提取基础信息和完整交易明细 Markdown。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Alipay_Statement", "Bank_Statement", "WeChatPay_Statement"]
    },
    {
      "id": "balance-sheet-extraction",
      "description": "按原始资产负债表 Skill 合同完整提取多年度财务数据并输出标准 JSON。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Balance_Sheet"]
    },
    {
      "id": "cash-flow-statement-extraction",
      "description": "按原始现金流量表 Skill 合同完整提取多年度财务数据并输出标准 JSON。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Cash_Flow_Statement"]
    },
    {
      "id": "document-type-routing",
      "description": "路由取数请求；可处理材料返回 route，普通对话、缺少材料或越界请求返回 respond。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "intent",
      "material_types": [
        "Alipay_Statement",
        "Balance_Sheet",
        "Bank_Statement",
        "Business_License",
        "Cash_Flow_Statement",
        "Common_invoice",
        "ID_Card",
        "Income_Statement",
        "Quota_invoice",
        "Taxi_invoice",
        "Train_ticket",
        "Valueadded_invoice",
        "WeChatPay_Statement",
        "other"
      ]
    },
    {
      "id": "income-statement-extraction",
      "description": "按原始利润表 Skill 合同完整提取多年度财务数据并输出标准 JSON。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Income_Statement"]
    },
    {
      "id": "other-material-handling",
      "description": "按原始 other Skill 合同返回无法识别说明。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["other"]
    }
  ]
}
```

## GET /api/agents/fetch/test-cases

目录接口只返回可搜索的元数据，避免一次加载所有长正文。`char_count` 按 Unicode code point 计数，
不是文件字节数：

```json
{
  "items": [
    {
      "id": "balance-sheet",
      "name": "资产负债表",
      "description": "结构化资产负债表测试材料",
      "char_count": 14541
    }
  ]
}
```

## GET /api/agents/fetch/test-cases/{case_id}

正文接口按稳定 `case_id` 返回一个案例。`content` 始终是 UTF-8 字符串；即使内容看起来像 JSON，
服务端也不会将它解析成 object 或 array。案例目录只读，浏览器中的临时编辑不会回写文件。

```json
{
  "id": "balance-sheet",
  "name": "资产负债表",
  "content": "任意文本、Markdown 或 JSON 样式文本"
}
```

## POST /api/agents/fetch/runs

### 请求

```http
POST /api/agents/fetch/runs HTTP/1.1
Content-Type: application/json
Accept: text/event-stream

{
  "conversation_id": "11111111-1111-4111-8111-111111111111",
  "message": "你好，请介绍一下你能做什么",
  "document_text": null,
  "thinking_level": "low"
}
```

请求字段：

| 字段 | 规则 |
| --- | --- |
| `conversation_id` | 可选 UUID；省略时服务端创建。第一版只在当前进程内复用 |
| `message` | 必填字符串，去除首尾空白后不能空；当前没有应用层长度上限 |
| `document_text` | 可选字符串；可省略、为 `null` 或空字符串，也可包含自然语言、Markdown 或 JSON 样式文本；不执行 JSON 格式校验 |
| `thinking_level` | 后端接受 `off`、`low`、`high`，默认 `low`；当前前端只提交 `low`/`high` |

自定义空材料输入支持纯对话；目录案例资产仍必须是非空、只读的 UTF-8 文本。当前 ConversationStore
只记录轮次标识，不能把 `conversation_id` 当成持久聊天历史；每次请求仍提交本轮完整 `message`，需要
处理材料时也提交本轮 `document_text`。上述省略、`null` 和空字符串是后端 API 合同；当前页面会把
省略、空字符串和纯空白统一提交为 `null`。

### SSE framing

每个 frame 使用同一个 `event_id` 同时作为 SSE `id:` 和 JSON 的 `event_id`；SSE `event:` 等于 JSON
`event_type`；`data:` 是完整 `RunEvent` JSON。frame 以空行结束。

响应头固定包含 `Cache-Control: no-cache, no-transform`、`X-Accel-Buffering: no` 和
`Connection: keep-alive`，用于降低浏览器、代理和反向代理缓冲。连接建立后先发送一个 SSE 注释心跳
`: keep-alive`，随后按 `SSE_HEARTBEAT_INTERVAL_MS` 在空闲时继续发送。注释不是业务事件，前端只用它
更新连接活动时间，不加入业务时间线。阶段、Capability 和模型请求等过程事件按产生顺序实时发送，不
等到整个运行结束后批量回放。

前端使用健康接口返回的 `stale_after_ms` 判断失活。超过阈值后停止当前流读取；若已收到 `run_id`，则
立即查询 `GET /api/runs/{run_id}`。记录仍为 `pending/running` 时，按 `heartbeat_interval_ms` 继续轮询，
最多持续一个 `stale_after_ms` 窗口。查询到 `completed/failed/cancelled` 后，把记录中的权威终态交给与
SSE 相同的 reducer；仍无法确认时显示 `stream_interrupted`，保留已有过程与指标。用户主动停止不进入
该恢复流程。

```text
id: 22222222-2222-4222-8222-222222222222
event: run.started
data: {"event_id":"22222222-2222-4222-8222-222222222222","run_id":"33333333-3333-4333-8333-333333333333","timestamp":"2026-08-01T08:00:00Z","event_type":"run.started","stage":"run","status":"running","message":"正在执行意图识别","data":{"trace_available":true,"conversation_id":"11111111-1111-4111-8111-111111111111","model":"deepseek-v4-flash","requested_thinking":"low","effective_thinking":"low"}}

```

普通对话、缺少材料、越界请求或已识别但未配置提取能力的材料会在 Run 1 后直接回答。成功时最终
`DirectAnswerResult` 只出现在最后一个 `run.completed`；前面的 `direct_answer.completed` 仅表示过程
状态，不携带最终结果：

对于省略、空字符串或纯空白的 `document_text`，即使模型错误返回 `route`，Runner 也会强制转换为
`DirectAnswerResult(reason="missing_document")`，不保存该意图、Skill 或执行 Run 2。模型返回的
`RespondDecision` 禁止使用 `unsupported_material`；该原因只由 Python Router 在已识别类型没有 YAML
路由时生成。

```text
event: run.completed
data: {"event_id":"44444444-4444-4444-8444-444444444444","run_id":"33333333-3333-4333-8333-333333333333","timestamp":"2026-08-01T08:00:02Z","event_type":"run.completed","stage":"run","status":"completed","message":"处理完成","usage_delta":{"requests":2,"tool_calls":1,"input_tokens":500,"output_tokens":80,"cache_read_tokens":0,"cache_write_tokens":0,"total_tokens":580},"data":{"trace_available":true,"conversation_id":"11111111-1111-4111-8111-111111111111","model":"deepseek-v4-flash","requested_thinking":"low","effective_thinking":"low","model_request_count":2,"run_count":1,"duration_ms":850.5,"result_format":"text","result":{"result_type":"direct_answer","reason":"chat","answer":"你好，我可以识别并提取受支持的信贷材料；也可以先说明需要补充哪些材料。"}}}

```

可处理材料进入 `route` 后会执行 Run 2，业务结果同样只在最终 `run.completed` 返回。例如，other
材料遵循原始 Skill 合同返回普通文本：

```text
event: run.completed
data: {"event_id":"55555555-5555-4555-8555-555555555555","run_id":"33333333-3333-4333-8333-333333333333","timestamp":"2026-08-01T08:00:03Z","event_type":"run.completed","stage":"run","status":"completed","message":"处理完成","usage_delta":{"requests":4,"tool_calls":2,"input_tokens":1200,"output_tokens":300,"cache_read_tokens":0,"cache_write_tokens":0,"total_tokens":1500},"data":{"trace_available":true,"conversation_id":"11111111-1111-4111-8111-111111111111","model":"deepseek-v4-flash","requested_thinking":"low","effective_thinking":"low","model_request_count":4,"run_count":2,"duration_ms":1850.5,"result_format":"text","result":"返回其他材料，无法识别"}}
```

`run_count` 是业务代码实际调用 `agent.run()` 的次数：直接回答为 1，结构化提取为 2。
`model_request_count` 等于全运行 PydanticAI `RunUsage.requests`，是这些 Run 内实际完成的模型请求数；
Capability 加载和重试都可能使它大于 Run 数。`tool_calls` 是公开 Usage 中的工具调用次数；Token 字段是
模型 Usage，不是文档块数或业务字段数。

SSE 由 `encode_sse(..., exclude_none=True)` 编码，因此值为 `None` 的可选字段会被省略，而不是输出
`null`。GET Trace 走 FastAPI JSON response model，公开可选字段可能显式序列化为 `null`；消费者应按
两个 endpoint 各自的序列化合同处理。

### FetchResult 与 result_format

`data.result` 是 `DirectAnswerResult | FetchBusinessResult`。直接回答使用固定
`result_type="direct_answer"`，包含 `reason`、`answer` 和可选 `detected_document_type`。业务结果不再
增加统一说明型包装，而是保持对应 Skill 的原始输出合同；`data.result_format` 告诉前端如何展示：

| `result_format` | 对应业务结果 | 结果合同 |
| --- | --- | --- |
| `json` | 当前三类财务 Skill，以及未来声明 JSON 的 Skill | 任意 JSON object；PydanticAI 只保证最终对象可解析和序列化，不校验具体业务字段 |
| `markdown` | 银行、支付宝、微信支付流水 | 原始流水 Skill 返回的 Markdown，包含基础信息和完整交易明细 |
| `text` | other 材料或直接回答 | other 返回原始 Skill 文本；直接回答仍返回 `DirectAnswerResult` 对象，但按普通文本展示其 `answer` |

JSON 模式统一使用 PydanticAI `output_type=dict[str, Any]`。框架负责向模型下发 JSON Schema、解析 Tool
Output、在格式不合法时重试，并在最终返回前完成通用对象校验；应用不再维护财务专属 Python Schema、
固定字段/行号、勾稽校验或每 Skill 一个 validator。业务字段正确性由对应 Skill 合同和后续业务系统负责。
字符串结果不尝试解析为 JSON。

Run 2 期间会额外发送临时预览：JSON 使用 `output.snapshot`，每帧携带经过 Pydantic partial validation
的累计对象并替换前端预览；Markdown/Text 使用 `output.delta`，每帧只携带新增字符并由前端追加。两类
高频事件不写入 RunStore，不能作为权威恢复数据；最终结果始终以 `run.completed.data.result` 为准。

任何最终 `result` 都只在 `run.completed.data.result` 返回。业务 `result` 只表达业务输出，不包含
`run_id`、Trace URL、Token、模型名或事件。平台 metadata 位于
`RunEvent` 顶层、`data` 的运行字段和 `usage_delta`；调用方不要把平台字段写回业务结果。

## GET /api/runs/{run_id}

路径参数是运行 UUID。下面是失败记录的完整去敏示例；成功记录会在 `events` 中保留已公开的
`run.completed.data.result`。

```json
{
  "run_id": "33333333-3333-4333-8333-333333333333",
  "conversation_id": "11111111-1111-4111-8111-111111111111",
  "status": "failed",
  "started_at": "2026-08-01T08:00:00Z",
  "duration_ms": 320.5,
  "requested_thinking": "low",
  "effective_thinking": "low",
  "model_name": "deepseek-v4-flash",
  "intent": null,
  "selected_skill_id": null,
  "intent_stage": {
    "name": "intent",
    "status": "failed",
    "duration_ms": 300.0,
    "usage": {
      "requests": 1,
      "tool_calls": 0,
      "input_tokens": 200,
      "output_tokens": 0,
      "cache_read_tokens": 0,
      "cache_write_tokens": 0,
      "total_tokens": 200
    }
  },
  "extraction_stage": null,
  "events": [
    {
      "event_id": "55555555-5555-4555-8555-555555555555",
      "run_id": "33333333-3333-4333-8333-333333333333",
      "timestamp": "2026-08-01T08:00:00Z",
      "event_type": "run.failed",
      "stage": "intent",
      "status": "failed",
      "message": "意图识别失败",
      "usage_delta": {
        "requests": 1,
        "tool_calls": 0,
        "input_tokens": 200,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "total_tokens": 200
      },
      "error": {
        "code": "intent_run_failed",
        "message": "意图识别失败",
        "stage": "intent"
      },
      "data": {
        "trace_available": true,
        "conversation_id": null,
        "model": "deepseek-v4-flash",
        "requested_thinking": "low",
        "effective_thinking": "low",
        "intent": null,
        "skill_id": null,
        "capability_id": null,
        "model_request_count": 1,
        "run_count": 1,
        "duration_ms": 320.5,
        "result_format": null,
        "result": null
      }
    }
  ],
  "usage": {
    "requests": 1,
    "tool_calls": 0,
    "input_tokens": 200,
    "output_tokens": 0,
    "cache_read_tokens": 0,
    "cache_write_tokens": 0,
    "total_tokens": 200
  },
  "trace_id": "0123456789abcdef0123456789abcdef",
  "span_id": "0123456789abcdef",
  "logfire_url": null,
  "error": {
    "code": "intent_run_failed",
    "message": "意图识别失败",
    "stage": "intent"
  }
}
```

Trace endpoint 不返回请求 Prompt、完整 `document_text`、Skill 正文、模型 raw output 或 reasoning。
它只返回 `PublicRunRecord` 允许的公开字段。第一版 RunStore 是内存实现，服务重启后旧 `run_id` 过期并
返回 `run_not_found`。

## 公开事件合同

`PUBLIC_EVENT_TYPES` 当前有 12 个公开事件：

| 事件 | 含义与常用数据 |
| --- | --- |
| `run.started` | 固定 `stage=run`、`status=running`；RunRecord 已建立，常用数据包括 Trace、会话、模型和 Thinking |
| `stage.started` | `stage` 只能是 `intent`/`extraction`，固定 `status=running` |
| `intent.completed` | 固定 `stage=intent`、`status=completed`，必须携带 `data.intent` |
| `direct_answer.completed` | 固定 `stage=router`、`status=completed`；只是过程状态，禁止携带 `error` 或最终 `result` |
| `skill.selected` | 固定 `stage=router`、`status=completed`，必须携带 `data.skill_id` |
| `capability.loaded` | `stage` 只能是 `intent`/`extraction`，固定 `status=completed`，必须携带 `data.capability_id` |
| `model.request.completed` | 一次模型请求完成；`stage` 只能是 `intent`/`extraction`，`status=completed`；携带单请求 `usage_delta` 和当前 Run 内正数 `model_request_count`，不携带 `error`/`result` |
| `stage.completed` | `stage` 只能是 `intent`/`extraction`，固定 `status=completed` |
| `output.snapshot` | JSON 临时预览；固定 `stage=extraction`、`status=running`，`data.result_format=json`、`partial=true`，携带累计对象；不含 Usage/Error，不写 RunStore |
| `output.delta` | Markdown/Text 临时预览；固定 `stage=extraction`、`status=running`，`partial=true`，携带非空 `data.delta`；不含 Usage/Error，不写 RunStore |
| `run.completed` | 成功终态；固定 `stage=run`、`status=completed`，`data.trace_available=true`，另含 Usage、两类计数、耗时、`result_format` 和业务 result |
| `run.failed` | 失败或取消终态；`status` 只能是 `failed`/`cancelled`，`stage` 保留 `run`、`intent`、`router` 或 `extraction` 的真实失败位置；另含安全 `error`、已用 Usage 和 `trace_available` |

`model.request.completed.data.model_request_count` 只在当前阶段、单次 `agent.run()` 内累计。如果进入
Run 2，提取阶段会重新计数。只有终态 `run.completed.data.model_request_count` 或
`run.failed.data.model_request_count` 才是全运行总数，等于 `RunUsage.requests`。
`run.completed.data.run_count`/`run.failed.data.run_count` 是实际 Run 数，当前业务只能是 1 次或 2 次；
它不能由模型请求事件数量推导。Runner 与 SSE 层共享一个仅属于本次请求的 `FetchRunProgress`；Runner
只在即将调用 `runtime.run_intent` 或 `runtime.run_extraction` 的边界增加 Run 数，PydanticAI 的共享
`RunUsage` 同样保存在该进度对象中。若 Runner 在发送终态前异常退出，SSE 兜底终态直接读取这份共享
快照，不从可能缺失、重复或阶段内重新计数的过程事件反推权威指标。

SSE 层以首个合法事件的 `run_id` 锁定本次流，并按 `event_id` 去重；重复事件和其他 Run 的事件不会
参与指标、终态判断或向客户端透传。公开告警只记录异常类型，不记录被拒绝事件的消息或载荷。

这 12 个是公开词汇表，不代表一次运行必须逐个出现，也不构成固定顺序快照。直接回答路径不会出现
`skill.selected`、提取阶段或输出预览；结构化提取路径才可能出现这些事件。高频 `output.snapshot`/
`output.delta` 只用于当前 SSE 连接，RunStore 不保存它们。客户端必须容忍可选事件、重复传输和将来新增
的合法组合，不能等待“收齐 12 个”才结束；以 `run.completed` 或
`run.failed` 为终态。

过程事件中的 Usage 和请求数用于实时反馈；`run.completed`/`run.failed` 权威携带最终
`usage_delta`、`run_count`、`model_request_count` 和 `duration_ms`。前端在收到终态时直接覆盖过程累计，
避免重复相加或因可选事件缺失而得到错误总计。

稳定 JSON 顶层字段是：`event_id`、`run_id`、`timestamp`、`event_type`、`stage`、`status`、
`message`，以及按事件出现的 `usage_delta`、`error`、`data`。`data` 的公开可选字段包括
`trace_available`、`conversation_id`、`model`、`requested_thinking`、`effective_thinking`、`intent`、`skill_id`、
`capability_id`、`model_request_count`、`run_count`、`duration_ms`、`result_format`、`result`、`partial`、
`delta`。

顶层 `run_id` 是事件流的运行身份；只有 `data.trace_available=true` 时，它才同时表示当前内存
RunStore 中可由 `GET /api/runs/{run_id}` 查询的持久化 Run 身份。真实 runner 会先创建 RunRecord，随后
发送带该标记的 `run.started`；正常 `run.completed` 和已持久化的 `run.failed` 也保留该标记。因此客户端
在收到真实 `run.started` 后即使立即 Abort、收不到服务端终态，仍可保留链路入口。

若 runner 在任何真实事件前失败，API 层会生成一个 `synthetic` `run.failed` 以安全结束 SSE。该事件仍有
满足事件模型的顶层 `run_id`，但 `data.trace_available=false`，这个 ID 不可查询，客户端不得生成 Trace
链接。若 API 是在已收到真实可查询 Run 事件后补终态，则沿用同一个 `run_id` 和可用标记。
`event_id` 只用于 SSE frame 去重与一致性校验，绝不能当成 RunStore ID。

`message` 是安全、可本地化的人类提示，不是稳定的程序分支键。消费者必须用 `event_type`、`status`、
`stage`、`data` 和 `error.code` 判断状态；不要解析中文 message，也不要把 message 当原始模型输出。

## 错误、HTTP 状态与断线

在 SSE 建立前发生的错误使用 JSON envelope：

```json
{
  "error": {
    "code": "model_not_configured",
    "message": "模型服务尚未配置",
    "stage": "run"
  }
}
```

这些前置失败不是一次已开始的模型运行。前端应保留后端安全错误并停止，不展示虚假的运行时间线、
Token、模型请求数、耗时或 Trace 链接。

| 场景 | HTTP / SSE | 公开 code |
| --- | --- | --- |
| 未配置模型即创建 Run | HTTP 503 | `model_not_configured` |
| 请求 JSON、空白/缺失/非字符串 `message`、非字符串 `document_text`、UUID、枚举或其他字段校验失败 | HTTP 422 | `invalid_run_request` |
| 查询不存在的测试案例 | HTTP 404 | `test_case_not_found` |
| 查询不存在或重启前的 Run | HTTP 404 | `run_not_found` |
| 意图模型失败 | 已建立的 SSE 保持 HTTP 200，终态事件 | `intent_run_failed` |
| 已识别但未配置提取能力的材料 | 已建立的 SSE 保持 HTTP 200，成功终态 | `DirectAnswerResult(reason="unsupported_material")` |
| 提取模型失败 | 已建立的 SSE 保持 HTTP 200，终态事件 | `extraction_run_failed` |
| 未分类内部故障 | HTTP 500 或 SSE 终态事件，取决于是否已开始流 | `internal_error` |

SSE 一旦开始就不能把 HTTP 状态改成 4xx/5xx，运行错误通过 `run.failed.error` 传输。服务端不会把内部
异常、完整请求或模型原始响应塞进错误 message。

浏览器断线或主动 Abort 会取消 runner。服务端尽力把内存记录标为 `cancelled`，并以
`client_disconnected` 保存安全错误；由于连接已经断开，客户端不保证还能收到对应 `run.failed`。
前端当前不自动重试，调用方若重试应创建新 Run，并自行处理业务幂等。
