# API 合同

全部接口以 `/api` 为前缀。JSON 接口使用 `application/json`；运行接口使用
`text/event-stream`。错误响应统一为：

```json
{
  "error": {
    "code": "model_not_configured",
    "message": "模型尚未配置"
  }
}
```

## GET /api/health

返回模型是否配置、当前模型、Skill 数和 SSE 健康参数。当前内置目录完整加载时 `skill_count=13`。

## GET /api/agents

返回三个独立产品入口。取数 Agent 为 `available`，分析和报告 Agent 为 `coming_soon`。

## GET /api/agents/fetch/skills

只返回在线目录的公开元数据，不返回 `SKILL.md` 正文。`content_hash` 是当前文件的 SHA-256；示例用
全零表示字段形状。

```json
{
  "items": [
    {
      "id": "account-statement-extraction",
      "description": "处理Bank_Statement银行流水、Alipay_Statement支付宝流水和WeChatPay_Statement微信流水，提取基础信息与完整交易明细。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "balance-sheet-extraction",
      "description": "处理Balance_Sheet资产负债表，完整提取多年度资产、负债和所有者权益数据。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "business-license",
      "description": "基于传入的证件图像结构化数据（含文本内容、区块bbox坐标信息），完成字段精准提取、字段级置信度打分、整体置信度计算、格式标准化校验、字段位置坐标绑定、标准化JSON输出。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "cash-flow-statement-extraction",
      "description": "处理Cash_Flow_Statement现金流量表，完整提取多年度经营、投资和筹资活动现金流数据。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "common-invoice-extraction",
      "description": "处理Common_invoice增值税普通发票，提取购销方、发票号码、商品明细、金额和税额。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "document-type-routing",
      "description": "识别提交材料的主形态和主要用途，输出document_type与other类信息维度tag。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "intent"
    },
    {
      "id": "id-card-extraction",
      "description": "处理ID_Card中国大陆居民身份证，提取姓名、公民身份号码、住址、有效期、置信度与bbox。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "income-statement-extraction",
      "description": "处理Income_Statement利润表或损益表，完整提取多年度收入、成本和利润数据。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "other-material-handling",
      "description": "处理other综合材料；仅当材料无法匹配任何专用业务Skill时返回无法识别说明。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "quota-invoice-extraction",
      "description": "处理Quota_invoice定额发票，提取发票代码、号码、票面金额并执行票面校验。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "taxi-invoice-extraction",
      "description": "处理Taxi_invoice出租车发票，提取发票代码、号码、运营单位、车牌、日期、时间和金额。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "train-ticket-extraction",
      "description": "处理Train_ticket火车票，提取始发站、终点站、车次、出发时间、票价和乘车人信息。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    },
    {
      "id": "value-added-invoice-extraction",
      "description": "处理Valueadded_invoice增值税发票，提取购销方、发票代码、号码、开票日期、金额和税额。",
      "enabled": true,
      "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "role": "business"
    }
  ]
}
```

## GET /api/agents/fetch/test-cases

返回只读测试案例元数据。当前目录按 `order` 返回四项：

```json
{
  "items": [
    {"id":"balance-sheet","name":"资产负债表","description":"结构化资产负债表测试材料","char_count":14541},
    {"id":"id-card","name":"身份证","description":"居民身份证OCR测试材料","char_count":10670},
    {"id":"business-license","name":"营业执照","description":"营业执照OCR测试材料","char_count":18133},
    {"id":"common-invoice","name":"电子发票（普通发票）","description":"电子发票（普通发票）OCR测试材料","char_count":7498}
  ]
}
```

## GET /api/agents/fetch/test-cases/{case_id}

返回单个测试案例正文。案例只用于填充页面输入，不会由后端隐藏注入运行请求。

## Skill 管理 API

管理接口第一版不鉴权，只允许本机或受控内网使用。它操作 `FETCH_ACTIVE_SKILLS_DIR` 指向的活动目录，
默认是 Git 忽略的 `backend/agent-skills/fetch`。每个 Skill 只包含一个 `SKILL.md`。构造快照时只增量补齐
活动目录缺失的内置 ID，不覆盖已有内容或停用状态；候选目录整体验证成功后才原子替换。

### GET /api/ops/fetch-skills

返回 `intent_skill_id` 和所有 Skill 的 `id/description/enabled/content_hash/builtin/role`。

### GET /api/ops/fetch-skills/{skill_id}

在目录字段基础上增加 `body`，不返回路径或隐藏文件。

### POST /api/ops/fetch-skills

新建业务 Skill：

```json
{
  "skill_id": "business-license-extraction",
  "description": "处理Business_License营业执照，提取统一社会信用代码、企业名称和法定代表人。",
  "enabled": true,
  "body": "# 营业执照处理\n\n完整业务规则。"
}
```

### POST /api/ops/fetch-skills/{skill_id}/save

```json
{
  "description": "处理Business_License营业执照，提取登记字段。",
  "enabled": true,
  "body": "# 营业执照处理\n\n更新后的完整规则。",
  "expected_hash": "0000000000000000000000000000000000000000000000000000000000000000"
}
```

服务端先校验候选目录，再原子替换目标 `SKILL.md`。哈希过期返回 HTTP 409。

### POST /api/ops/fetch-skills/{skill_id}/delete

请求体只包含 `expected_hash`。意图 Skill 和内置业务 Skill 禁止删除；内置业务 Skill 应改为停用。自定义
业务 Skill 可以删除。

### POST /api/ops/fetch-skills/{skill_id}/restore-builtin

请求体只包含 `expected_hash`。内置 Skill 恢复为随代码发布的基线。

### POST /api/ops/fetch-debug/runs

使用未保存草稿构造一次性 Skill 快照并发送 SSE，不写入正式在线目录：

```json
{
  "message": "身份证 OCR 内容",
  "thinking_level": "low",
  "skill_override": {
    "skill_id": "id-card-extraction",
    "description": "处理ID_Card身份证",
    "enabled": true,
    "body": "# 身份证提取\n\n草稿规则。"
  }
}
```

## POST /api/agents/fetch/runs

请求体：

```json
{
  "conversation_id": null,
  "message": "用户提交的原始材料",
  "thinking_level": "low"
}
```

Run1 模型先输出严格裸 JSON：

```json
{"document_type":"Business_License","tag":""}
```

Run1 请求单独携带 DeepSeek JSON Output 的 `response_format={"type":"json_object"}`。平台仍按字符串接收
模型输出，并执行下述严格 JSON 合同校验；Run2 请求不携带该参数。

平台完成通用 JSON 校验并包装为 route decision，再通过 SSE 发送：

```text
id: aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa
event: decision.completed
data: {"event_type":"decision.completed","stage":"intent","status":"completed","data":{"decision":{"decision":"route","intent":{"document_type":"Business_License","tag":""}}}}
```

Run2 只发送字符串增量：

```text
id: bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb
event: output.delta
data: {"event_type":"output.delta","stage":"extraction","status":"running","data":{"result_format":"text","partial":true,"delta":"{\"company_name\":"}}
```

成功终态的 `result_format` 固定为 `text`，业务结果保持原始字符串：

```text
id: cccccccc-cccc-4ccc-8ccc-cccccccccccc
event: run.completed
data: {"event_type":"run.completed","stage":"run","status":"completed","data":{"trace_available":true,"conversation_id":"22222222-2222-4222-8222-222222222222","model":"deepseek-v4-flash","requested_thinking":"low","effective_thinking":"low","model_request_count":3,"run_count":2,"duration_ms":1530,"result_format":"text","result":"{\"company_name\":\"示例企业\"}"}}
```

Run2 达到模型输出长度上限时不改写结果，也不自动重试。终态仍为成功，并在 Agent 消息和链路页展示可选警告：

```json
{
  "result_format": "text",
  "result": "模型已生成的原始字符串",
  "warnings": [
    {
      "code": "model_output_truncated",
      "message": "模型输出达到长度上限，结果可能不完整",
      "stage": "extraction"
    }
  ]
}
```

`warnings` 只允许出现在 `run.completed.data`，单条警告只包含 `code`、`message` 和 `stage`。

SSE 序列化省略值为 `None` 的可选字段，减少高频载荷。`GET Trace` 返回固定结构时，可选字段会以
`null` 出现。客户端必须以事件自身的 `event_id` 去重，以 `run.completed` 或 `run.failed` 判断终态。

## GET /api/runs/{run_id}

返回可查询的 RunRecord，用于链路页和断线恢复。顶层 `selected_skill_id` 记录 Run2 实际加载的业务
Capability；它不是 Run1 `FetchDecision` 的字段。高频 `output.delta` 不写 RunStore，因此恢复接口返回
阶段事件和权威终态，不返回逐字符预览。

若 SSE 断线但已有真实 `run_id`，前端查询该接口确认终态。连接在首个真实事件前失败时使用 synthetic
本地 ID，该 ID 不可查询。`run.started.data.trace_available` 表示本次真实 ID 是否支持
`GET /api/runs/{run_id}`。

## 公开事件合同

| 事件 | 约束 |
| --- | --- |
| `run.started` | 运行开始，包含会话、模型、Thinking 和 `data.trace_available` |
| `stage.started` | 在对应 `agent.run()` 调用前立即发送；stage 为 `intent` 或 `extraction` |
| `decision.completed` | 携带平台包装后的完整 Run1 分类 JSON |
| `skill.selected` | Run2 实际选中的业务 Skill |
| `capability.loaded` | Capability 已加载；当前正常业务只会出现在 extraction |
| `model.request.completed` | 单次模型请求完成及 Usage 增量 |
| `stage.completed` | 阶段完成 |
| `output.delta` | Run2 字符串增量，`result_format=text`、`partial=true` |
| `run.completed` | 成功权威终态；可选 `data.warnings` 描述结果不完整等非失败状态 |
| `run.failed` | 失败或取消权威终态 |

`model.request.completed.data.model_request_count` 是当前阶段、单次 `agent.run()` 内的计数，每个 Run 会
重新计数。`run.completed.data.model_request_count` 是全运行总数；
`run.completed.data.run_count` 是实际 Run 数；成功请求当前为 2 次，Run1 失败时可能为 1 次。模型请求数最终来自共享
`RunUsage.requests`，Capability 加载可能让它大于 Run 数。

`model.request.completed` 只声明请求已经完成，并携带框架可确认的 Usage 增量。模型首个输出前没有可确认的
Token 或百分比进度时，服务端不会填造进度数据。

服务端发出的真实 `event_id` 是流内去重身份。首个真实事件前的 synthetic 客户端 ID 仅用于页面状态，
不可查询；只有 `run.started` 后的真实 ID 才能用于 `GET /api/runs/{run_id}`。

## 常见错误

- `model_not_configured`：未配置模型 Key。
- `skill_config_invalid`：在线 Skill 快照非法或扫描期间变化。
- `skill_selection_failed`：Run2 加载多个业务 Skill。
- `model_service_auth_failed`：模型上游返回 401 或 403。
- `model_request_timeout`：模型上游返回 408 或 504。
- `model_rate_limited`：模型上游返回 429。
- `model_service_unavailable`：模型上游返回 5xx，但 504 归入超时。
- `model_request_rejected`：模型上游返回其他 4xx。
- `intent_output_empty`：Run1 返回空内容。
- `intent_output_invalid_json`：Run1 返回非法 JSON 或 Markdown 代码块。
- `intent_output_contract_mismatch`：Run1 JSON 字段、类型或稳定 ID 不符合合同。
- `intent_output_truncated`：Run1 以 `finish_reason=length` 结束，分类结果按失败处理。
- `model_content_filtered`：模型响应被内容安全策略拦截。
- `model_tool_call_incomplete`：模型工具调用没有完整生成。
- `model_response_invalid`：模型返回了框架无法接受的响应。
- `model_request_failed`：非 HTTP 模型请求异常。
- `intent_run_failed`：Run1 其他未分类的非 HTTP 异常。
- `skill_edit_conflict`：`expected_hash` 已过期。
- `run_not_found`：运行记录不存在。
- `extraction_run_failed`：Run2 的非 HTTP 提取异常。

模型错误会保留实际阶段 `intent` 或 `extraction`。服务端日志只记录阶段、模型名、错误类别、HTTP 状态、
安全的 `retry-after` 和 `finish_reason`，不记录材料正文、响应 body、认证头或完整异常字符串。

JSON 字符串解析失败不是后端运行错误。前端应按原始 Markdown/文本展示，不能改写成功终态。
