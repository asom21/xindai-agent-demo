# Skill 目录与动态加载

## 两层目录

```text
backend/skills/fetch/                 # 随代码发布的内置只读基线
└── {skill_id}/SKILL.md
backend/agent-skills/fetch/           # Git 忽略的在线运行目录
└── {skill_id}/SKILL.md
```

在线目录是当前运行的 source of truth。首次初始化时，`SkillWorkspace` 从内置基线复制；后续每次构造
快照前只补充活动目录中缺失的内置 ID，不覆盖已有正文、description 或停用状态。缺失项会先与活动目录
合并到候选目录，整体验证通过后再原子替换；同名非法目录或候选校验失败时启动失败，原活动目录不变。
内置版本仍用于 `restore-builtin`，自定义 Skill 没有可恢复的内置版本。

目录通过环境变量配置：

```dotenv
FETCH_BUILTIN_SKILLS_DIR=skills/fetch
FETCH_ACTIVE_SKILLS_DIR=agent-skills/fetch
```

相对路径以 `backend` 为基准，绝对路径直接使用。内置目录必须存在，活动目录允许首次启动时自动创建。
两个目录不能相同，也不能互相嵌套，避免初始化、恢复或原子替换时覆盖基线。

当前十三个稳定 ID：

| ID | 角色 | 来源 |
| --- | --- | --- |
| `document-type-routing` | intent | `skill-01-info.md` |
| `balance-sheet-extraction` | business | `skill-02-Balance_Sheet.md` |
| `business-license` | business | 在线创建后提升为内置营业执照基线 |
| `cash-flow-statement-extraction` | business | `skill-03-Cash_Flow_Statement.md` |
| `income-statement-extraction` | business | `skill-04-Income_Statement.md` |
| `account-statement-extraction` | business | 原三类流水 Skill |
| `other-material-handling` | business | `skill-06-other.md` |
| `id-card-extraction` | business | 身份证 OCR 合同 |
| `train-ticket-extraction` | business | `1 - 副本 (5).md` 火车票规范 |
| `taxi-invoice-extraction` | business | `1 - 副本 (6).md` 出租车发票规范 |
| `quota-invoice-extraction` | business | `1 - 副本 (7).md` 定额发票规范 |
| `common-invoice-extraction` | business | `1 - 副本 (8).md` 增值税普通发票规范 |
| `value-added-invoice-extraction` | business | `1 - 副本 (9).md` 增值税发票规范 |

原 `skill-01-input.md` 已迁移为只读测试案例，不参与 Runtime instructions。

## 页面测试案例

页面案例目录位于 `examples/fetch-agent/test-cases/catalog.toml`，正文放在同目录的 `texts/*.txt`。当前按
目录顺序提供 `balance-sheet`、`id-card`、`business-license` 和 `common-invoice` 四项。接口只先返回
名称、说明和字符数，用户选择后再读取正文；新增案例由目录驱动，不需要修改前端组件。

## SKILL.md 合同

每个文件使用 UTF-8，并从 YAML frontmatter 开始：

```markdown
---
name: business-license-extraction
description: 处理Business_License营业执照，提取统一社会信用代码、企业名称、法定代表人等字段。
metadata:
  role: business
  enabled: true
---

# 营业执照处理

这里保存完整业务提示词。
```

约束如下：

- `name` 必须与父目录稳定 ID 一致，使用小写字母、数字和单连字符。
- `description` 必填。业务 Skill 必须明确包含适用的材料类型 ID 和材料名称，这是 Run2 选择能力的
  主要依据。
- `metadata.role` 只能是 `intent` 或 `business`。
- `metadata.enabled` 决定 Skill 是否进入当前可用快照；唯一意图 Skill 不允许停用。
- Markdown body 必填。现有业务 Skill 的正文保持原业务合同，不因平台改造删减流程。
- `allowed-tools`、`hooks` 或正文中的文字不会自动授予 Tool 权限。

`metadata.role` 和 `metadata.enabled` 都必须显式存在且类型正确。运行时不会再通过
`document-type-routing` 等固定 ID 猜测角色；缺少或非法元数据会让当前 Skill 快照整体无效。旧版
`runtime.yml` 仍会在首次读取时一次性迁移到 frontmatter，迁移完成后按同一严格合同加载。

Harness `Skills(root)` 只发现 immediate-child：根目录的直接子目录中必须存在 `SKILL.md`。references、
assets 和 bundled scripts 可以随 Skill 存在，但本项目第一版只读取 `SKILL.md`，不会执行 bundled
scripts。

## Run1 分类

`document-type-routing` 的正文直接注入 Run1 Agent instructions，不通过 Capability 加载。材料类型列表、
分类规则和 `other` tag 规则都由这个 Skill 维护，不在 Python 中复制一份业务枚举或路由表。普通聊天、
缺少材料和无法识别文本不设直接回复分支，由 Skill 统一分类为 `other`。

Run1 模型只输出裸 JSON：

```json
{
  "document_type": "Business_License",
  "tag": ""
}
```

Python 只做通用合同校验：顶层字段必须恰好是 `document_type` 和 `tag`，两个值必须为字符串，
`document_type` 必须符合稳定 ID 格式。平台校验后补充 `decision=route` 包装；业务支持状态由 Run2 判断。
非法 JSON、Markdown 代码块、缺字段或额外字段都会让 Run1 失败，不重试，也不降级为 `other`。
Run1 请求额外启用 DeepSeek JSON Output，但仍以字符串接收并由 Python 校验；Run2 不携带 JSON Output
参数。

## Run2 动态选择

Run2 使用一个通用 `Agent[None, str]`。请求级 `Skills(root, include=[...])` 只包含当前启用的业务 Skill，
向模型暴露稳定 ID 和 description。输入固定包含完整 Run1 JSON 与原始材料：

```text
<routing_result>
{"document_type":"Business_License","tag":""}
</routing_result>

<document>
用户提交的完整原始材料
</document>
```

模型根据 `intent.document_type`、材料内容和 description 选择能力：

- 匹配一个业务 Skill：调用 `load_capability`，加载完整正文后生成结果。
- 没有匹配 Skill：不加载 Capability，返回“已识别但暂未配置”的自然语言结果。这是正常业务结果。
- 加载多个业务 Skill：Runtime 返回 `skill_selection_failed`，不会同时执行多个业务流程。

Run2 结果始终按原始字符串接收。平台不为每个 Skill 建 Pydantic 业务输出模型，也不对业务字段、勾稽
关系或 JSON 完整性做重试校验。运行中只发送 `output.delta` 文本增量；Skill 返回合法 JSON 字符串时，
前端在成功终态后负责格式化显示。Run2 达到输出长度上限时仍成功返回已经生成的原始字符串，并附带
`model_output_truncated` 警告；平台不自动重试或补全。

## 材料类型目录

当前意图 Skill 能识别：

`Balance_Sheet`、`Cash_Flow_Statement`、`Income_Statement`、`Bank_Statement`、
`Alipay_Statement`、`WeChatPay_Statement`、`ID_Card`、`Business_License`、
`Valueadded_invoice`、`Common_invoice`、`Quota_invoice`、`Taxi_invoice`、`Train_ticket` 和 `other`。

当前启用业务 Skill 覆盖三类财务报表、三类流水、身份证、营业执照、五类票据和 `other`。第一版规模
较小，直接暴露全部启用业务 Skill 摘要，不做向量检索；未匹配业务 Skill 的新类型仍返回暂不支持，
这里也没有独立 `ambiguous` 路由状态。

## 请求级热更新

`SkillWorkspace` 和 `FetchRuntimeProvider` 按全部 `SKILL.md` 内容计算请求级指纹：

1. 先补充活动目录中缺失的内置 ID；已有同 ID Skill 和自定义 Skill 不变。
2. 指纹未变化时复用不可变的 `SkillRegistry`、Harness `Skills` 和 Agent 快照。
3. 指纹变化时在锁内重新扫描并构造新快照，下一次请求立即使用。
4. 扫描期间文件再次变化或配置非法时，新请求返回 `skill_config_invalid`，不使用半更新状态。
5. 已开始的 Run 固定使用已取得的快照，中途不会切换 Skill。

保存操作先在候选目录完成校验，再通过临时目录和 `os.replace` 原子替换目标目录。`content_hash` 是当前
`SKILL.md` 的 SHA-256；提交的 `expected_hash` 过期时返回 HTTP 409，防止覆盖其他编辑者或磁盘修改。

## 在线管理

浏览器入口 `/ops/skills` 只编辑稳定 ID、description、启用状态和 Markdown 正文，并支持未保存草稿的
在线调试。意图 Skill 的稳定 ID、role、启用状态不可修改；业务 Skill 可以新增、启停或恢复内置版本。
自定义业务 Skill 可以删除；内置业务 Skill 应通过停用退出选择范围，不能删除后制造下一次补齐的歧义。

公开 `/api/agents/fetch/skills` 只返回 `id`、`description`、`enabled`、`content_hash` 和 `role`；管理
API 才返回正文。管理接口第一版没有鉴权，只允许本机或受控内网使用。

Skill/Tool 解耦。本项目没有“静态 Skill→Tool 绑定表”；Tool 必须由 Runtime 单独注册，并在服务端做
权限、参数、幂等和审计校验。
