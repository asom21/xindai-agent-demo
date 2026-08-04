# 身份证取数 Skill 轻量接入设计

> 历史设计：本文记录身份证 Skill 最初接入全局 YAML Router 的方案，已被当前“Run1 裸 JSON 分类 +
> Run2 基于 Skill ID/description 动态加载”的实现取代。当前合同以仓库 README、`docs/api.md`、
> `docs/model-adapter.md` 和 `docs/skills.md` 为准；下文不作为现行配置或实施依据。

## 目标

为取数 Agent 增加中国大陆居民身份证 OCR 结构化提取能力。Run 1 识别为 `ID_Card` 后，Python Router 加载唯一的 `id-card-extraction` Skill，Run 2 输出 JSON。

## 设计边界

- 新增 `backend/skills/fetch/id-card-extraction/SKILL.md`，保留用户提供的字段、置信度、bbox、格式校验和 JSON 输出合同。
- `backend/config/fetch-routes.yml` 将 `ID_Card` 从 `unsupported_types` 移到 `routes`，并声明 `output_mode: json`。
- 不新增身份证专属 Python Pydantic 模型、validator 或硬编码字段映射。
- PydanticAI 继续通过通用 `dict[str, Any]` 输出合同保证最终结果是可序列化的 JSON object；业务字段完整性与正确性由 Skill 提示词约束。
- 原有五个业务 Skill 内容及 SHA-256 保持不变。

## 数据流

1. 前端只提交聊天框可见的单一 `message`。
2. Run 1 返回 `document_type=ID_Card` 的 route 决策。
3. Router 读取 YAML，选择 `id-card-extraction` 与 `json` 输出模式。
4. Run 2 接收同一份原始 `message`，加载身份证 Skill 并通过 SSE 发送 JSON 快照。
5. `run.completed` 返回最终权威 JSON、Usage、实际 2 Run 与 Trace。

## 已知边界

模型生成的字段置信度不是 OCR 引擎的统计校准概率。轻量方案也不会由 Python 确定性校验身份证校验码、日期真实性或 bbox 是否与原始版面完全对应；若后续需要强业务校验，应扩展为每个 Skill 自带声明式 JSON Schema/规则文件，而不是为每类材料新增 Python 代码。

## 验证

- Registry 能发现第 7 个 Skill，元数据和正文可读取。
- `ID_Card` 路由到 `id-card-extraction`，输出模式为 `json`，不再属于 unsupported。
- Fake Runtime 路径执行 2 Run，并将身份证 Skill 结果作为 JSON 终态返回。
- 真实 DeepSeek 使用现有身份证 OCR 输入完成 2 Run，不返回资产负债表内容。
- 原五个业务 Skill 哈希保持冻结值。
