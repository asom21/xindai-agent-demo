# 取数 Skill 规范

取数 Skill 位于 `backend/skills/fetch`。后端启动时，`SkillRegistry` 使用 PydanticAI Harness 0.14.0
扫描目录、校验 frontmatter、计算 SHA-256，并为每个 Skill 创建只包含该 Skill 的延迟 Capability
快照。前端通过只读 API 查看元数据，不能读取或编辑正文。

## 六个稳定 Skill ID 与迁移来源

以下映射来自仓库设计/迁移证据和当前目录，原文件名只用于追踪来源，不是运行时 ID：

| 原始材料 | 当前目录 / Skill ID | 角色 |
| --- | --- | --- |
| `skill-01-info.md` | `document-type-routing` | 意图识别 |
| `skill-02-Balance_Sheet.md` | `balance-sheet-extraction` | 资产负债表提取 |
| `skill-03-Cash_Flow_Statement.md` | `cash-flow-statement-extraction` | 现金流量表提取 |
| `skill-04-Income_Statement.md` | `income-statement-extraction` | 利润表提取 |
| `skill-05-Bank_Statement  Alipay_Statement    Alipay_Statement.md` | `account-statement-extraction` | 三类账户流水共用 |
| `skill-06-other.md` | `other-material-handling` | other 综合材料处理 |

原 `skill-01-input.md` 不是 Skill；它已清洗为
`examples/fetch-agent/balance-sheet-input.json`，用于结构化示例接口。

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
description: 从结构化财务报表区块中提取资产负债表字段、金额、置信度、坐标和校验语义。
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

标准化正文必须描述输入边界、完整业务流程、输出 Pydantic 类型、字段语义、置信度、bbox、空值、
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

- 意图 Run 的 `include` 只暴露 `document-type-routing`。
- 提取 Run 的 `include` 只暴露 Python Router 选出的唯一业务 Skill。
- 模型必须通过框架的 `load_capability` 加载当前唯一 Capability 后，才能按 Skill instructions 和
  Pydantic output schema 生成结果。

Skill 加载与 Tool 预注册/权限分离。Skill 只提供按需 instructions；Tool 必须由 Agent/Runtime 独立
注册并通过单独的权限策略治理。当前项目不执行 Skill 包内脚本，也不创建静态 Skill→Tool 绑定表，
更不会让 Skill 文件自行授予工具权限。

## 材料类型路由

`backend/config/fetch-routes.yml` 是当前业务路由的唯一 source of truth。Run 1 返回 `MaterialType`，
Python Router 只执行通用结构与安全校验后，按该 YAML 选择业务 Skill、结果种类和 validator；这些
MaterialType→Skill/validator 定义不在 Python 中复制。下表只是当前 YAML 内容的可读快照：

| MaterialType | 业务 Skill | `output_kind` | validator |
| --- | --- | --- | --- |
| `Balance_Sheet` | `balance-sheet-extraction` | `financial_statement` | `balance_sheet` |
| `Cash_Flow_Statement` | `cash-flow-statement-extraction` | `financial_statement` | `cash_flow_statement` |
| `Income_Statement` | `income-statement-extraction` | `financial_statement` | `income_statement` |
| `Bank_Statement` | `account-statement-extraction` | `account_statement` | `account_statement` |
| `Alipay_Statement` | `account-statement-extraction` | `account_statement` | `account_statement` |
| `WeChatPay_Statement` | `account-statement-extraction` | `account_statement` | `account_statement` |
| `other` | `other-material-handling` | `other_material` | `other_material` |

原 skill-05 对应的后三类账户流水统一使用 `account-statement-extraction`：完整逐行提取、保留原始列顺序，
不做统计分析，也不根据支付渠道创建三份重复 Skill。

以下类型会被意图识别，但当前明确列入 `unsupported_types`，Router 立即停止，不能猜测 fallback 到
`other`：

```text
Valueadded_invoice
Common_invoice
Quota_invoice
Taxi_invoice
Train_ticket
ID_Card
Business_License
```

当前 Registry 的 `enabled` 固定为 `true`，当前类型模型也没有独立 `ambiguous` 枚举。因而文档不能
虚构“disabled 自动换另一个 Skill”或“ambiguous 自动选最像类型”的行为。若未来引入 disabled 或
ambiguous 状态，必须先扩展明确合同、错误码和测试，然后停止运行并返回受控错误；在合同存在前一律
不猜测 fallback。未知枚举、YAML 覆盖缺口、重复/冲突路由同样在启动或校验阶段失败。

应用启动时会把 YAML 引用与实际 `SkillRegistry` 和 validator registry 对账：intent Skill、每个可执行
业务 Skill、每个 validator ID 都必须存在。该检查在创建模型 Runtime 之前执行，因此即使无模型 Key
也不会掩盖坏配置。对账只验证通用引用存在性，不建立静态 Skill→Tool 表，也不把业务路由重新硬编码
回 Python。路由结构校验会直接拒绝同一 Skill 映射到多个 `output_kind`，因此该约束不依赖模型 Key；
Pydantic Runtime 中的同类检查仍作为防御性校验保留。

## 三类业务结果

- 财务报表 Skill 输出 `FinancialStatementResult`，包含 `report_info`、`periods[].fields[]`、置信度和
  `ValidationSummary`；金额使用数值/null，不能伪造 0 或格式化成带分隔符的字符串。
- 账户流水 Skill 输出 `AccountStatementResult`，包含 metadata、原始 `columns` 和逐行 transactions。
- other Skill 只处理 Run 1 已判定为 `other` 的材料，输出 `OtherMaterialResult`；已识别但 unsupported
  的发票、证照、票据不能偷偷降级为 other。

输出由 Pydantic schema 和 Python validator 约束，Skill 不应要求模型返回额外 JSON 文本包装、Skill
路径、Tool ID、平台 `run_id`、Token 或 Trace URL。

## 修改与安全边界

1. 编辑对应 `SKILL.md`，保持 frontmatter、目录名、字段和业务流程完整，不因流程复杂而删减步骤。
2. 运行后端 Skill/Runtime 测试，确认六个 ID、路由覆盖、hash、元数据和输出合同。
3. 重启后端。Registry 和 Agent 在服务启动时建立快照，修改文件后不会热刷新。
4. 通过 `GET /api/agents/fetch/skills` 核对新 `content_hash` 和 description；前端仍然只读不可编辑。

公开 Skill metadata 只包含 `id`、`description`、`enabled`、`content_hash`、`role` 和材料类型。API、
事件、Trace、日志不得暴露完整 Skill 正文；Skill 正文也不得包含真实密钥、用户敏感长 payload、原始
思维链或可执行的隐式权限声明。
