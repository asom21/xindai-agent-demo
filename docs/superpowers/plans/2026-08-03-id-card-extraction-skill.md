# 身份证取数 Skill Implementation Plan

> 历史计划：本文记录基于 `fetch-routes.yml` 和 `output_mode` 的旧实施步骤，已被当前动态 Skill 加载
> 方案取代，不应继续执行。当前合同以仓库 README、`docs/api.md`、`docs/model-adapter.md` 和
> `docs/skills.md` 为准。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 以 Skill 与 YAML 路由配置为取数 Agent 增加 `ID_Card` JSON 提取能力。

**Architecture:** 复用现有通用 Skill Registry、FetchRouteTable 与 PydanticAI JSON Runtime。身份证业务规则只存在于独立 `SKILL.md`，不新增 Python 业务 Schema 或 validator。

**Tech Stack:** Python 3.13、FastAPI、PydanticAI 2.21、PydanticAI Harness 0.14、Pytest、YAML、SSE。

---

### Task 1: 先锁定身份证 Skill 与路由合同

**Files:**
- Modify: `backend/tests/runtime/test_skills.py`
- Modify: `backend/tests/agents/fetch/test_runner.py`

- [ ] 增加测试：Registry 必须包含 `id-card-extraction`，正文包含身份证核心字段、bbox、置信度规则和纯 JSON 输出要求。
- [ ] 增加测试：`FetchRouteTable.select(MaterialType.ID_CARD)` 返回 `skill_id=id-card-extraction`、`output_mode=json`。
- [ ] 增加测试：Fake Runtime 的 ID_Card 路径执行 2 Run 并返回 JSON。
- [ ] 运行定向 Pytest，确认测试因 Skill/路由尚不存在而失败。

### Task 2: 最小实现身份证 Skill 与路由

**Files:**
- Create: `backend/skills/fetch/id-card-extraction/SKILL.md`
- Modify: `backend/config/fetch-routes.yml`

- [ ] 创建符合现有 Registry frontmatter 约束的 `id-card-extraction` Skill。
- [ ] 保留用户提供的字段范围、置信度、bbox、格式规则和最终 JSON 模板。
- [ ] 将 `ID_Card` 从 `unsupported_types` 移入 `routes`，声明 `output_mode: json`。
- [ ] 运行定向测试，确认全部通过。

### Task 3: 同步公开文档与完成验证

**Files:**
- Modify: `README.md`
- Modify: `docs/api.md`
- Modify: `docs/skills.md`
- Modify: `G:/idea/ths-ai-prd/xindai-agent-demo项目说明书.md`

- [ ] 更新 Skill 数量、支持材料清单和 `ID_Card` 路由说明。
- [ ] 运行后端完整 Pytest、Ruff、Pyright，以及前端完整测试、ESLint、TypeScript 和生产构建。
- [ ] 核对原五个业务 Skill SHA-256 不变。
- [ ] 重启服务，使用现有身份证 OCR 输入执行一次真实 DeepSeek `low` 流程，核对 SSE、JSON 终态、2 Run、Usage 与 Trace。
