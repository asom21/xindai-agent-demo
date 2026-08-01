# HTTP 与 SSE API

后端 FastAPI router 的统一前缀是 `/api`。除取数运行外，接口返回 JSON；创建取数运行返回
`text/event-stream`。以下合同以 `backend/app/api/routes.py`、`backend/app/agents/contracts.py`、
`backend/app/agents/fetch/models.py` 和 `backend/app/runtime/events.py` 为准。

## Endpoint 总览

| Method | Path | 用途 |
| --- | --- | --- |
| GET | `/api/health` | 健康状态、模型配置状态、启动模型和 Skill 数量 |
| GET | `/api/agents` | 三个独立 Agent 的产品目录 |
| GET | `/api/agents/fetch/skills` | 取数 Agent 的只读 Skill 目录 |
| GET | `/api/examples/fetch/balance-sheet` | 返回仓库中的结构化资产负债表示例 |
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
  "storage": "memory"
}
```

`status=ok` 表示应用和目录已启动，不等价于模型已配置；是否可运行取数由
`model_configured` 表示。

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
      "description": "从结构化 OCR 或文档区块中逐行提取银行、支付宝或微信支付流水，并保持原始字段与列顺序。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Alipay_Statement", "Bank_Statement", "WeChatPay_Statement"]
    },
    {
      "id": "balance-sheet-extraction",
      "description": "从结构化财务报表区块中完整提取资产负债表多年度科目，并保留固定行次、同义词、坐标与勾稽语义。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Balance_Sheet"]
    },
    {
      "id": "cash-flow-statement-extraction",
      "description": "从结构化财务报表区块中完整提取现金流量表多年度科目，并保留三类活动、固定行次、方向与勾稽公式。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Cash_Flow_Statement"]
    },
    {
      "id": "document-type-routing",
      "description": "识别结构化文档的主材料类型；综合授信或尽调材料归为 other，并为 other 返回受控信息标签。",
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
      "description": "从结构化财务报表区块中完整提取利润表多期间科目，并保留固定行次、加减语义、坐标与利润勾稽公式。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["Income_Statement"]
    },
    {
      "id": "other-material-handling",
      "description": "处理 Run1 已识别为 other 的综合材料或确实无法归类材料，并输出受控标签、摘要和原文分段。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business",
      "material_types": ["other"]
    }
  ]
}
```

## GET /api/examples/fetch/balance-sheet

该接口没有请求体，返回 `examples/fetch-agent/balance-sheet-input.json` 的完整 JSON 数组。为了避免在文档
复制敏感长 payload，调用方应直接保存响应：

```powershell
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/examples/fetch/balance-sheet" |
  ConvertTo-Json -Depth 20 | Set-Content -Encoding utf8 balance-sheet-input.json
```

响应顶层是数组，每项是结构化文档 block，例如：

```json
[
  {
    "type": "text",
    "text": "资产负债表",
    "text_level": 1,
    "bbox": [10, 10, 180, 36],
    "page_idx": 0
  },
  {
    "type": "table",
    "table_caption": ["编制单位：示例企业", "单位：元"],
    "table_footnote": [],
    "table_body": "<table><tr><td>项目</td><td>2025年12月31日</td></tr></table>",
    "bbox": [10, 50, 980, 900],
    "page_idx": 0
  }
]
```

## POST /api/agents/fetch/runs

### 请求

```http
POST /api/agents/fetch/runs HTTP/1.1
Content-Type: application/json
Accept: text/event-stream

{
  "conversation_id": "11111111-1111-4111-8111-111111111111",
  "message": "请识别材料并提取结构化字段",
  "document_payload": [
    {
      "type": "text",
      "text": "资产负债表 2025年12月31日",
      "bbox": [10, 10, 300, 40],
      "page_idx": 0
    }
  ],
  "thinking_level": "medium"
}
```

请求字段：

| 字段 | 规则 |
| --- | --- |
| `conversation_id` | 可选 UUID；省略时服务端创建。第一版只在当前进程内复用 |
| `message` | 必填，1 到 4,000 字符 |
| `document_payload` | 必填 JSON object 或 array；数字必须有限，不能包含非标准 JSON 常量 |
| `thinking_level` | `off`、`low`、`medium`、`high`，默认 `medium` |

当前 ConversationStore 记录轮次标识，但每次请求仍提交本轮完整 `message` 和 `document_payload`；不要把
`conversation_id` 当成持久会话或省略业务输入的依据。

### SSE framing

每个 frame 使用同一个 `event_id` 同时作为 SSE `id:` 和 JSON 的 `event_id`；SSE `event:` 等于 JSON
`event_type`；`data:` 是完整 `RunEvent` JSON。frame 以空行结束。

```text
id: 22222222-2222-4222-8222-222222222222
event: run.started
data: {"event_id":"22222222-2222-4222-8222-222222222222","run_id":"33333333-3333-4333-8333-333333333333","timestamp":"2026-08-01T08:00:00Z","event_type":"run.started","stage":"run","status":"running","message":"正在执行意图识别","data":{"trace_available":true,"conversation_id":"11111111-1111-4111-8111-111111111111","model":"deepseek-v4-flash","requested_thinking":"medium","effective_thinking":"medium"}}

```

成功时最后一个 frame 是 `run.completed`，其 `data` 同时携带平台指标和业务结果：

```text
event: run.completed
data: {"event_id":"44444444-4444-4444-8444-444444444444","run_id":"33333333-3333-4333-8333-333333333333","timestamp":"2026-08-01T08:00:02Z","event_type":"run.completed","stage":"run","status":"completed","message":"处理完成","usage_delta":{"requests":4,"tool_calls":2,"input_tokens":1200,"output_tokens":300,"cache_read_tokens":0,"cache_write_tokens":0,"total_tokens":1500},"data":{"trace_available":true,"conversation_id":"11111111-1111-4111-8111-111111111111","model":"deepseek-v4-flash","requested_thinking":"medium","effective_thinking":"medium","model_request_count":4,"run_count":2,"duration_ms":1850.5,"validation":{"status":"passed","checks":[],"missing_fields":[]},"result":{"result_kind":"other_material","status":"success","document_type":"other","tags":["经营与产品信息"],"summary":"示例材料摘要","sections":[{"title":"业务概况","content":"示例内容","confidence":95,"page_indexes":[0]}],"validation":{"status":"passed","checks":[],"missing_fields":[]}}}}

```

`run_count=2` 表示取数编排调用两次 `agent.run()`；`model_request_count` 是这两个 Run 中实际完成的
模型请求数。`Usage.requests` 是累计模型请求 Usage，`tool_calls` 包括公开 Usage 统计中的工具调用次数；
Token 字段是模型 Usage，不是文档 block 数或业务字段数。

SSE 由 `encode_sse(..., exclude_none=True)` 编码，因此值为 `None` 的可选字段会被省略，而不是输出
`null`。GET Trace 走 FastAPI JSON response model，公开可选字段可能显式序列化为 `null`；消费者应按
两个 endpoint 各自的序列化合同处理。

### 业务 result 三类

`data.result` 通过 `result_kind` 区分三个消费者合同：

| `result_kind` | 对应业务结果 | 关键字段 |
| --- | --- | --- |
| `financial_statement` | 资产负债表、现金流量表、利润表 | `report_info`、`periods[].fields[]`、`confidence_score`、`validation` |
| `account_statement` | 银行、支付宝、微信支付流水 | `metadata`、`columns`、`transactions[].cells[]`、`confidence_score` |
| `other_material` | 综合材料或确实无法归类材料 | `tags`、`summary`、`sections[]` |

业务 `result` 只表达业务输出，不包含 `run_id`、Trace URL、Token、模型名或事件。平台 metadata 位于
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
  "requested_thinking": "medium",
  "effective_thinking": "medium",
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
        "requested_thinking": "medium",
        "effective_thinking": "medium",
        "intent": null,
        "skill_id": null,
        "capability_id": null,
        "model_request_count": null,
        "run_count": null,
        "duration_ms": 320.5,
        "validation": null,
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
  "validation": null,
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

Trace endpoint 不返回请求 Prompt、完整 `document_payload`、Skill 正文、模型 raw output 或 reasoning。
它只返回 `PublicRunRecord` 允许的公开字段。第一版 RunStore 是内存实现，服务重启后旧 `run_id` 过期并
返回 `run_not_found`。

## 公开事件合同

`PUBLIC_EVENT_TYPES` 当前有 10 个公开事件：

| 事件 | 含义与常用数据 |
| --- | --- |
| `run.started` | RunRecord 已建立；`data.trace_available=true`，顶层 `run_id` 可用于 Trace 查询；另含 `conversation_id`、模型、requested/effective Thinking |
| `stage.started` | 某阶段开始；阶段由 `stage` 标识 |
| `intent.completed` | 意图识别完成；`data.intent` |
| `skill.selected` | Python Router 选出业务 Skill；`data.skill_id` |
| `capability.loaded` | 延迟 Capability 已加载；`data.capability_id` |
| `model.request.completed` | 一次模型请求完成；`usage_delta`、当前阶段内累计 `model_request_count` |
| `validation.completed` | 校验完成；`data.validation` |
| `stage.completed` | `intent` 或 `extraction` 阶段完成 |
| `run.completed` | 成功终态；`data.trace_available=true`，另含 Usage、两类计数、耗时、校验和业务 result |
| `run.failed` | 失败或取消终态；`data.trace_available` 明确顶层 `run_id` 是否可查询，另含安全 `error` 与已用 Usage |

`model.request.completed.data.model_request_count` 只在当前阶段、单次 `agent.run()` 内累计。意图 Run
结束后，Run 2 的提取阶段会重新计数。只有终态
`run.completed.data.model_request_count` 才是两次 Run 的全运行总数，它等于意图 Run 与提取 Run
各自模型请求数之和。

这 10 个是公开词汇表，不代表一次运行必须逐个出现，也不构成固定顺序快照。当前 runner 的常见成功
路径会发出 `run.started`、阶段开始、Capability/模型请求、`intent.completed`、`skill.selected` 和
`run.completed`；当前生产发射点没有保证单独发出 `validation.completed`、`stage.completed`。客户端必须
容忍可选事件、重复传输和将来新增的合法组合，不能等待“收齐 10 个”才结束；以 `run.completed` 或
`run.failed` 为终态。

稳定 JSON 顶层字段是：`event_id`、`run_id`、`timestamp`、`event_type`、`stage`、`status`、
`message`，以及按事件出现的 `usage_delta`、`error`、`data`。`data` 的公开可选字段包括
`trace_available`、`conversation_id`、`model`、`requested_thinking`、`effective_thinking`、`intent`、`skill_id`、
`capability_id`、`model_request_count`、`run_count`、`duration_ms`、`validation`、`result`。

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

| 场景 | HTTP / SSE | 公开 code |
| --- | --- | --- |
| 未配置模型即创建 Run | HTTP 503 | `model_not_configured` |
| 请求 JSON、message、UUID 或 document_payload 校验失败 | HTTP 422 | `invalid_document_payload` |
| 查询不存在或重启前的 Run | HTTP 404 | `run_not_found` |
| 示例文件读取失败 | HTTP 500 | `internal_error` |
| 意图模型失败 | 已建立的 SSE 保持 HTTP 200，终态事件 | `intent_run_failed` |
| 已识别但未支持的材料类型 | 已建立的 SSE 保持 HTTP 200，终态事件 | `unsupported_material_type` |
| 提取模型失败 | 已建立的 SSE 保持 HTTP 200，终态事件 | `extraction_run_failed` |
| 请求或 Token Usage 超限 | 已建立的 SSE 保持 HTTP 200，终态事件 | `usage_limit_exceeded` |
| 未分类内部故障 | HTTP 500 或 SSE 终态事件，取决于是否已开始流 | `internal_error` |

SSE 一旦开始就不能把 HTTP 状态改成 4xx/5xx，运行错误通过 `run.failed.error` 传输。服务端不会把内部
异常、完整请求或模型原始响应塞进错误 message。

浏览器断线或主动 Abort 会取消 runner。服务端尽力把内存记录标为 `cancelled`，并以
`client_disconnected` 保存安全错误；由于连接已经断开，客户端不保证还能收到对应 `run.failed`。
前端当前不自动重试，调用方若重试应创建新 Run，并自行处理业务幂等。
