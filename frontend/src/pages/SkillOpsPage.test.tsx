import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  fetchOpsSkill,
  fetchOpsSkillCatalog,
  openFetchDebugRun,
  saveFetchSkill,
} from "../features/skill-ops/services/skillOpsApi";
import type {
  OpsSkillCatalog,
  OpsSkillDetail,
} from "../features/skill-ops/types";
import { SkillOpsPage } from "./SkillOpsPage";

vi.mock("../features/skill-ops/services/skillOpsApi", () => ({
  createFetchSkill: vi.fn(),
  deleteFetchSkill: vi.fn(),
  fetchOpsSkill: vi.fn(),
  fetchOpsSkillCatalog: vi.fn(),
  openFetchDebugRun: vi.fn(),
  restoreBuiltinSkill: vi.fn(),
  saveFetchSkill: vi.fn(),
}));

const catalog: OpsSkillCatalog = {
  intent_skill_id: "document-type-routing",
  items: [
    {
      id: "document-type-routing",
      description: "材料类型路由",
      content_hash: "a".repeat(64),
      builtin: true,
      role: "intent",
      enabled: true,
    },
    {
      id: "id-card-extraction",
      description: "居民身份证结构化提取",
      content_hash: "b".repeat(64),
      builtin: true,
      role: "business",
      enabled: true,
    },
  ],
};

const detail: OpsSkillDetail = {
  ...catalog.items[0],
  body: "# 材料类型识别\n\n使用运行时注入目录。",
};

const businessDetail: OpsSkillDetail = {
  ...catalog.items[1],
  body: "# 身份证提取\n\n提取身份证字段。",
};

const renderPage = () => render(<MemoryRouter><SkillOpsPage /></MemoryRouter>);

beforeEach(() => {
  vi.mocked(fetchOpsSkillCatalog).mockResolvedValue(catalog);
  vi.mocked(fetchOpsSkill).mockImplementation(async (id) =>
    id === businessDetail.id ? businessDetail : detail);
  vi.mocked(saveFetchSkill).mockImplementation(async (id, request) => ({
    ...(id === businessDetail.id ? businessDetail : detail),
    description: request.description,
    body: request.body,
    enabled: request.enabled,
    content_hash: "d".repeat(64),
  }));
});

afterEach(() => vi.clearAllMocks());

describe("SkillOpsPage", () => {
  it("loads the intent Skill, previews Markdown, and saves with optimistic locking", async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByRole("heading", { name: "Skill 配置中心" })).toBeInTheDocument();
    expect(await screen.findByDisplayValue("材料类型路由")).toBeInTheDocument();
    expect(screen.getByText("使用运行时注入目录。")).toBeInTheDocument();
    expect(screen.getByText("意图 Skill")).toBeInTheDocument();

    const description = screen.getByRole("textbox", { name: "Skill 描述" });
    const body = screen.getByRole("textbox", { name: "Skill Markdown 正文" });
    await user.clear(description);
    await user.type(description, "在线修改的意图规则");
    await user.type(body, "\n新增分类要求");
    expect(screen.getByText("未保存")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "保存 Skill" }));

    expect(saveFetchSkill).toHaveBeenCalledWith(
      "document-type-routing",
      expect.objectContaining({
        description: "在线修改的意图规则",
        expected_hash: "a".repeat(64),
      }),
    );
    expect(await screen.findByText("已保存，下一次请求使用新快照")).toBeInTheDocument();
  });

  it("changes a business Skill enabled state without route configuration", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByDisplayValue("材料类型路由");
    expect(screen.getByRole("combobox", { name: "启用状态" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: /id-card-extraction/ }));
    await screen.findByDisplayValue("居民身份证结构化提取");
    await user.selectOptions(screen.getByRole("combobox", { name: "启用状态" }), "disabled");
    await user.click(screen.getByRole("button", { name: "保存 Skill" }));

    expect(saveFetchSkill).toHaveBeenCalledWith(
      "id-card-extraction",
      expect.objectContaining({
        enabled: false,
      }),
    );
  });

  it("debugs the unsaved Skill runtime draft and expands Run1 JSON", async () => {
    const user = userEvent.setup();
    vi.mocked(openFetchDebugRun).mockImplementation(async (_request, onEvent) => {
      onEvent({
        event_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        run_id: "11111111-1111-4111-8111-111111111111",
        timestamp: "2026-08-01T08:00:00Z",
        event_type: "decision.completed",
        stage: "intent",
        status: "completed",
        message: "意图识别完成",
        data: {
          decision: {
            decision: "route",
            intent: {
              document_type: "ID_Card",
              tag: "",
            },
          },
        },
      });
    });
    renderPage();
    await screen.findByDisplayValue("材料类型路由");
    await user.type(
      screen.getByRole("textbox", { name: "Skill Markdown 正文" }),
      "\n未保存调试规则",
    );
    await user.click(screen.getByRole("tab", { name: "在线调试" }));
    await user.type(screen.getByRole("textbox", { name: "调试输入" }), "身份证材料");
    await user.click(screen.getByRole("button", { name: "开始调试" }));

    await waitFor(() => expect(openFetchDebugRun).toHaveBeenCalled());
    expect(vi.mocked(openFetchDebugRun).mock.calls[0]?.[0]).toMatchObject({
      skill_override: {
        body: expect.stringContaining("未保存调试规则"),
        enabled: true,
      },
    });
    expect(screen.getByRole("button", { name: /意图识别结果/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByText(/"tag"/)).toBeInTheDocument();
  });
});
