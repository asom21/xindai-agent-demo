# 取数 Skill 规范

取数 Skill 位于 `backend/skills/fetch`。后端启动时，`SkillRegistry` 使用 PydanticAI Harness 0.14.0
扫描目录、校验 frontmatter、计算 SHA-256，并为每个 Skill 创建只包含该 Skill 的延迟 Capability
快照。前端通过只读 API 查看元数据，不能读取或编辑正文。

## 六个稳定 Skill ID 与迁移来源

以下映射来自仓库设计/迁移证据和当前目录，原文件名只用于追踪来源，不是运行时 ID：

| 原始材料 | 当前目录 / Skill ID | 角色 |
| --- | --- | --- |
| `skill-01-info.md` | `document-type-routing` | 请求路由与材料类型识别 |
| `skill-02-Balance_Sheet.md` | `balance-sheet-extraction` | 资产负债表提取 |
| `skill-03-Cash_Flow_Statement.md` | `cash-flow-statement-extraction` | 现金流量表提取 |
| `skill-04-Income_Statement.md` | `income-statement-extraction` | 利润表提取 |
| `skill-05-Bank_Statement  Alipay_Statement    Alipay_Statement.md` | `account-statement-extraction` | 三类账户流水共用 |
| `skill-06-other.md` | `other-material-handling` | other 综合材料处理 |

原 `skill-01-input.md` 不是 Skill；它已转换为只读文本案例
`examples/fetch-agent/test-cases/texts/balance-sheet.txt`，并由同目录 `catalog.toml` 提供稳定 ID、名称、
说明和顺序。案例正文始终作为 UTF-8 字符串读取，即使看起来像 JSON 也不由案例注册表解析。

## 测试案例注册表

测试案例与运行 Skill 分目录治理。`TestCaseRegistry` 在启动时读取 `catalog.toml`，按 `order`、`id`
稳定排序；目录接口只返回 `id`、`name`、`description` 和按 Unicode code point 计算的 `char_count`，正文
通过单案例接口按需加载。这样案例数量和正文长度增长时，不会让页面启动请求一次下载全部材料。

`catalog.toml` 的 `file` 必须是规范 POSIX 相对路径，正文只允许 UTF-8 `.txt`/`.md`。启动校验会拒绝
重复 ID、空或纯空白的 `name`/`description`、缺失或空正文、非法编码、不支持扩展名、目录伪装文件，
以及盘符、UNC、反斜杠、NTFS ADS、`.`/`..`、非规范路径和解析后逃逸根目录的符号链接。目录案例
只读；前端临时编辑的是浏览器内副本，不会回写仓库文件。

当前六个运行 ID 必须与目录名一致：

```text
backend/skills/fetch/
├── account-statement-extraction/SKILL.md
├── balance-sheet-extraction/SKILL.md
├── cash-flow-statement-extraction/SKILL.md
├── document-type-routing/SKILL.md
├── income-statement-extraction/SKILL.md
└── other-material-handling/SKILL.md
```

## Agent Skills frontmatter

每个 `SKILL.md` 必须使用 UTF-8，并从 YAML frontmatter 开始：

```markdown
---
name: balance-sheet-extraction
description: 按原始资产负债表 Skill 合同完整提取多年度财务数据并输出标准 JSON。
---

# 资产负债表提取
```

当前 Harness 规则：

- 第一行和关闭行都必须是独立的 `---`。
- `description:` 必填且去除空白后不能空；Agent Skills 建议不超过 1,024 字符，超过时 Harness 发出警告。
- `name:` 可省略并回退为父目录名；本项目显式填写，且标准化后必须与父目录完全一致。
- 名称最多 64 字符，只允许小写字母/数字和单个连字符，不能以连字符开头、结尾或出现连续连字符。
- frontmatter 不能出现重复 key。
- `allowed-tools`、`model`、`hooks` 等行为字段即使被解析，也不会在 Harness 0.14.0 中激活；不要借此
  绕过 Runtime 的 Tool 和权限策略。

标准化正文必须描述输入边界、完整业务流程、输出格式与字段语义、置信度、bbox、空值、
异常和停止条件。不要在 Skill 中放测试公司、密钥、本机路径、固定模型、HTTP endpoint 或 Tool 权限。

## Harness 0.14.0 发现边界

`Skills(path)` 把传入路径当作 Skill library。它只发现该根目录的 immediate-child：直接子目录中
存在 `SKILL.md` 的目录才成为 Skill。

- 应传入 `backend/skills/fetch`，不能直接传某个含 `SKILL.md` 的 Skill 包目录。
- 根目录自身的 `SKILL.md` 不是一个可发现 Skill，Harness 会拒绝把 Skill 包当 library。
- 更深层嵌套的 `group/example/SKILL.md` 不会递归发现。
- Skill 包内的 references、assets 或 `bundled scripts` 可以作为文件存在，但 Harness 当前只加载
  `SKILL.md` 的 description 和 Markdown body；bundled scripts 当前不执行。
- library 在 `Skills(...)` 构造时扫描一次，不会热更新。

`SkillRegistry` 在构造前后分别读取 `SKILL.md` bytes 并计算 `content_hash`。如果扫描期间文件变化、
Harness ID 与文件集合不一致、ID 重复或路径逃逸根目录，启动失败，不使用半更新快照。

## 每次 Run 的 include 与 Skill/Tool 边界

启动时 Registry 为每个 ID 构造 `Skills(root, include=[skill_id])`，并验证结果恰好只有该 ID：

- Run 1 的 `include` 只暴露 `document-type-routing`；它输出 `FetchDecision`，可以直接回复，也可以进入
  材料路由。
- 只有 Run 1 返回 `route` 且 YAML 存在可执行路由时才创建提取 Run；其 `include` 只暴露 Python
  Router 选出的唯一业务 Skill。
- 模型必须通过框架的 `load_capability` 加载当前唯一 Capability 后，才能按 Skill instructions 和
  当前 `output_mode` 对应的 PydanticAI output schema 生成结果。

Skill 加载与 Tool 预注册/权限分离。Skill 只提供按需 instructions；Tool 必须由 Agent/Runtime 独立
注册并通过单独的权限策略治理。当前项目不执行 Skill 包内脚本，也不创建静态 Skill→Tool 绑定表，
更不会让 Skill 文件自行授予工具权限。

## 材料类型路由

`backend/config/fetch-routes.yml` 是当前业务路由的唯一 source of truth。Run 1 加载
`document-type-routing`，输出判别联合 `FetchDecision`：

该 Skill 当前 frontmatter description 是：“路由取数请求；可处理材料返回 route，普通对话、缺少材料或
越界请求返回 respond。”文档描述和公开 Skill 目录必须保持一致。

- `decision=respond`：返回 `DirectAnswerResult`。普通对话使用 `reason=chat`；用户要求取数但没有有效
  材料时使用 `missing_document`；分析、报告等越界请求使用 `out_of_scope`。此分支不执行 Python
  Router 或提取 Run。模型不得返回 `unsupported_material`，该原因只属于 Python Router。
- `decision=route`：返回完整 `IntentResult`。模型必须给出真实受控 `MaterialType`；即使该类型当前未
  配置业务 Skill，也不能自行降级为 `other`。

Python Router 只在 `route` 分支执行通用结构与安全校验，再按 YAML 选择业务 Skill 与 `output_mode`；
这些 MaterialType→Skill/输出模式定义不在 Python 中复制。下表只是当前 YAML 内容的可读
快照：

| MaterialType | 业务 Skill | `output_mode` |
| --- | --- | --- |
| `Balance_Sheet` | `balance-sheet-extraction` | `json` |
| `Cash_Flow_Statement` | `cash-flow-statement-extraction` | `json` |
| `Income_Statement` | `income-statement-extraction` | `json` |
| `Bank_Statement` | `account-statement-extraction` | `markdown` |
| `Alipay_Statement` | `account-statement-extraction` | `markdown` |
| `WeChatPay_Statement` | `account-statement-extraction` | `markdown` |
| `other` | `other-material-handling` | `text` |

原 skill-05 对应的后三类账户流水统一使用 `account-statement-extraction`：完整逐行提取、保留原始列顺序，
不做统计分析，也不根据支付渠道创建三份重复 Skill。

以下类型会被 Run 1 真实识别，但当前明确列入 `unsupported_types`，Router 不执行提取 Run，也不能
猜测 fallback 到 `other`：

```text
Valueadded_invoice
Common_invoice
Quota_invoice
Taxi_invoice
Train_ticket
ID_Card
Business_License
```

Router 为这类材料生成明确 `DirectAnswerResult(reason="unsupported_material")`，说明已识别类型和尚未
配置的提取能力；这是一条成功的 1 Run 直接回答路径，不是结构化业务结果。

Runner 还会独立校验输入边界：当 `document_text` 缺失、为空或只有空白时，即使模型错误输出
`decision=route`，也会强制返回 `missing_document`，不持久化模型给出的意图/Skill，不执行提取 Run。

当前 Registry 的 `enabled` 固定为 `true`，当前类型模型也没有独立 `ambiguous` 枚举。因而文档不能
虚构“disabled 自动换另一个 Skill”或“ambiguous 自动选最像类型”的行为。若未来引入 disabled 或
ambiguous 状态，必须先扩展明确合同、错误码和测试，然后停止运行并返回受控错误；在合同存在前一律
不猜测 fallback。未知枚举、YAML 覆盖缺口、重复/冲突路由同样在启动或校验阶段失败。

应用启动时会把 YAML 引用与实际 `SkillRegistry` 对账：intent Skill 和每个可执行业务 Skill 都必须
存在，`output_mode` 只能是 `json`、`markdown`、`text`。该检查在创建模型 Runtime 之前执行，因此即使
无模型 Key也不会掩盖坏配置。对账只验证通用引用存在性，不建立静态 Skill→Tool 表，也不把业务路由
重新硬编码回 Python。路由结构校验会直接拒绝同一 Skill 映射到多个 `output_mode`，因此该约束不依赖模型 Key；
Pydantic Runtime 中的同类检查仍作为防御性校验保留。

## 直接回答与三类业务结果

`FetchResult` 包含 `DirectAnswerResult | FetchBusinessResult`。直接回答的 `result_type` 固定为
`direct_answer`，`answer` 是可直接展示的自然语言；它只由最终 `run.completed` 返回，
`direct_answer.completed` 事件只表示过程状态。前端把所有最终结果作为 Agent 对话消息展示，并按终态
`result_format` 选择 JSON、Markdown 或普通文本渲染，不再维护独立的旧结果面板。

- 三类财务报表 Skill 声明 `output_mode=json`。Runtime 统一使用 PydanticAI
  `output_type=dict[str, Any]`，只保证最终结果是可解析、可序列化的 JSON object；具体字段、置信度、
  bbox 和业务关系仍由各自 Skill 描述，不再复制成 Python 财务模型。
- 账户流水 Skill 直接输出原始 Markdown，包含基础信息和完整交易明细；不会再转换成通用
  `metadata/columns/transactions` 说明对象。
- other Skill 只处理 Run 1 已判定为 `other` 的材料，并按原合同返回普通文本“返回其他材料，无法识别”；
  已识别但 unsupported 的发票、证照、票据不能偷偷降级为 other。

应用不再维护财务专属 Pydantic Schema、固定字段/行号、勾稽校验或 validator registry。新增 Skill
只需增加目录、编写完整 `SKILL.md` 并在 YAML 声明 `output_mode`，无需修改 Python 结果模型或注册校验器。
PydanticAI 仍负责 JSON Tool Output 的 Schema 下发、解析、格式重试和最终对象校验；它不保证业务字段
完整性或财务正确性。Skill 不应要求模型附加 Skill 路径、Tool ID、平台 `run_id`、Token、Trace URL
或另一层说明型 JSON 包装。

Run 2 的临时输出也按 `output_mode` 统一：JSON 发送累计 `output.snapshot`，Markdown/Text 发送
`output.delta` 字符增量。它们只用于当前 SSE 预览，不写入 RunStore；权威结果仍由
`run.completed.data.result` 返回。

## 修改与安全边界

1. 编辑对应 `SKILL.md`，保持 frontmatter、目录名、字段和业务流程完整，不因流程复杂而删减步骤。
2. 运行后端 Skill/Runtime 测试，确认六个 ID、路由覆盖、hash、元数据和输出合同。
3. 重启后端。Registry 和 Agent 在服务启动时建立快照，修改文件后不会热刷新。
4. 通过 `GET /api/agents/fetch/skills` 核对新 `content_hash` 和 description；前端仍然只读不可编辑。

公开 Skill metadata 只包含 `id`、`description`、`enabled`、`content_hash`、`role` 和材料类型。API、
事件、Trace、日志不得暴露完整 Skill 正文；Skill 正文也不得包含真实密钥、用户敏感长文本、原始
思维链或可执行的隐式权限声明。
