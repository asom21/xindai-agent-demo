/// <reference types="node" />

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { appRoutes } from "../app/routes";
import {
  fetchBalanceSheetExample,
  fetchHealthStatus,
  fetchSkillCatalog,
  openFetchRun,
} from "../features/fetch-agent/services/fetchAgentApi";
import type { FetchBusinessResult, RunEvent, UsageSnapshot } from "../features/fetch-agent/types";
import { FetchAgentPage } from "./FetchAgentPage";

const fetchAgentStyles = readFileSync(
  "src/styles/fetch-agent.css",
  "utf8",
);
const tokens = readFileSync(
  "src/styles/tokens.css",
  "utf8",
);

vi.mock("../features/fetch-agent/services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../features/fetch-agent/services/fetchAgentApi")>()),
  fetchBalanceSheetExample: vi.fn(),
  fetchHealthStatus: vi.fn(),
  fetchSkillCatalog: vi.fn(),
  openFetchRun: vi.fn(),
}));

const health = vi.mocked(fetchHealthStatus);
const skills = vi.mocked(fetchSkillCatalog);
const run = vi.mocked(openFetchRun);

const onlineHealth = {
  status: "ok" as const,
  model_configured: true,
  model: "deepseek-v4-flash",
  skill_count: 6,
  storage: "memory" as const,
};

const RUN_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";

const usage = (): UsageSnapshot => ({
  requests: 3,
  tool_calls: 1,
  input_tokens: 120,
  output_tokens: 30,
  cache_read_tokens: 10,
  cache_write_tokens: 4,
  total_tokens: 150,
});

const otherResult = (): FetchBusinessResult => ({
  result_kind: "other_material",
  status: "success",
  document_type: "other",
  tags: ["经营与产品信息"],
  summary: "星河科技主营企业服务。",
  sections: [],
});

const runEvent = (
  eventId: string,
  eventType: RunEvent["event_type"],
  overrides: Partial<RunEvent> = {},
): RunEvent => ({
  event_id: eventId,
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:00Z",
  event_type: eventType,
  stage: "run",
  status: "running",
  message: "安全公共事件",
  ...overrides,
});

const startedEvent = (): RunEvent =>
  runEvent("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "run.started", {
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: onlineHealth.model,
      requested_thinking: "medium",
      effective_thinking: "medium",
    },
  });

const completedEvent = (): RunEvent =>
  runEvent("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "run.completed", {
    status: "completed",
    usage_delta: usage(),
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: onlineHealth.model,
      requested_thinking: "medium",
      effective_thinking: "medium",
      model_request_count: 3,
      run_count: 2,
      duration_ms: 1530,
      result: otherResult(),
    },
  });

const renderPage = () => render(<MemoryRouter><FetchAgentPage /></MemoryRouter>);

const colorToken = (name: string): string => {
  const match = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(tokens);
  if (!match) {
    throw new Error(`Missing color token: ${name}`);
  }
  return match[1];
};

const luminance = (hex: string): number => {
  const channels = [1, 3, 5].map((offset) => {
    const channel = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return channel <= 0.04045
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
};

const contrast = (first: string, second: string): number => {
  const lighter = Math.max(luminance(first), luminance(second));
  const darker = Math.min(luminance(first), luminance(second));
  return (lighter + 0.05) / (darker + 0.05);
};

afterEach(() => {
  vi.clearAllMocks();
});

describe("FetchAgentPage", () => {
  it("uses an opaque focus indicator token with at least 3:1 surface contrast", () => {
    const focusBlocks = fetchAgentStyles
      .split("}")
      .filter((rule) => rule.includes(":focus-visible"))
      .map((rule) => rule.slice(rule.lastIndexOf("{") + 1));
    expect(focusBlocks.length).toBeGreaterThan(0);
    for (const block of focusBlocks) {
      expect(block).toMatch(/outline:\s*3px solid var\(--color-primary\)/);
      expect(block).not.toMatch(/transparent|color-mix|opacity/i);
    }

    const primary = colorToken("color-primary");
    expect(contrast(primary, colorToken("color-surface"))).toBeGreaterThanOrEqual(3);
    expect(contrast(primary, colorToken("color-background"))).toBeGreaterThanOrEqual(3);
  });

  it("renders the fetch workspace with read-only model and an enabled conversation composer", async () => {
    health.mockResolvedValue(onlineHealth);
    renderPage();

    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回首页" })).toHaveAttribute("href", "/");
    expect(screen.getByLabelText("测试 JSON 与 Thinking 设置")).toBeInTheDocument();
    expect(screen.getByLabelText("取数对话区")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "测试 JSON" })).toHaveValue("[]");
    expect(screen.getByRole("button", { name: "中" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: "消息输入" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "发送" })).toBeDisabled();

    expect(await screen.findByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByText("服务在线")).toHaveAttribute("role", "status");
    expect(run).not.toHaveBeenCalled();
    expect(fetchBalanceSheetExample).not.toHaveBeenCalled();
  });

  it("keeps the page visible while safely reporting offline health", async () => {
    health.mockRejectedValue(new Error("secret health payload"));
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("服务离线");
    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.queryByText("secret health payload")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "消息输入" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "发送" })).toBeDisabled();
  });

  it("reports online but unconfigured model without pretending it can run", async () => {
    health.mockResolvedValue({ ...onlineHealth, model_configured: false });
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("模型未配置");
    expect(screen.getByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "发送" })).toBeDisabled();
    expect(run).not.toHaveBeenCalled();
  });

  it("enables sending only for a non-empty message, valid JSON, ready service, and idle run", async () => {
    const user = userEvent.setup();
    health.mockResolvedValue(onlineHealth);
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(startedEvent());
          signal?.addEventListener(
            "abort",
            () => reject(new DOMException("aborted", "AbortError")),
            { once: true },
          );
        }),
    );
    renderPage();

    const composer = screen.getByRole("textbox", { name: "消息输入" });
    const send = screen.getByRole("button", { name: "发送" });
    expect(send).toBeDisabled();
    await screen.findByText("服务在线");

    await user.type(composer, "提取材料");
    expect(send).toBeEnabled();
    fireEvent.change(screen.getByRole("textbox", { name: "测试 JSON" }), {
      target: { value: "{" },
    });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "测试 JSON" }), {
      target: { value: '[{"page":1}]' },
    });
    expect(send).toBeEnabled();

    await user.keyboard("{Shift>}{Enter}{/Shift}");
    expect(run).not.toHaveBeenCalled();
    expect(composer).toHaveValue("提取材料\n");
    await user.keyboard("{Enter}");

    expect(run).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("button", { name: "停止" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "测试 JSON" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "中" })).toBeDisabled();
  });

  it("keeps business results and platform metrics in separate aria regions", async () => {
    const user = userEvent.setup();
    health.mockResolvedValue(onlineHealth);
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(
        runEvent("cccccccc-cccc-4ccc-8ccc-cccccccccccc", "intent.completed", {
          stage: "intent",
          status: "completed",
          data: {
            intent: {
              document_type: "other",
              tags: ["经营与产品信息"],
              confidence: 0.95,
              reason_summary: "其他经营材料",
            },
          },
        }),
      );
      onEvent(completedEvent());
    });
    renderPage();

    await screen.findByText("服务在线");
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "提取这份材料");
    await user.click(screen.getByRole("button", { name: "发送" }));

    const resultRegion = await screen.findByRole("region", { name: "取数结果" });
    const metricsRegion = screen.getByRole("region", { name: "运行信息" });
    expect(within(resultRegion).getByText("星河科技主营企业服务。")).toBeInTheDocument();
    expect(resultRegion).not.toHaveTextContent(RUN_ID);
    expect(metricsRegion).toHaveTextContent(RUN_ID);
    expect(metricsRegion).toHaveTextContent("150");
    expect(within(metricsRegion).getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      `/runs/${RUN_ID}`,
    );
  });

  it("stops an active run and shows a stable cancellation message without retrying", async () => {
    const user = userEvent.setup();
    health.mockResolvedValue(onlineHealth);
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(startedEvent());
          signal?.addEventListener(
            "abort",
            () => reject(new DOMException("secret abort body", "AbortError")),
            { once: true },
          );
        }),
    );
    renderPage();

    await screen.findByText("服务在线");
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "启动后取消");
    await user.click(screen.getByRole("button", { name: "发送" }));
    await user.click(await screen.findByRole("button", { name: "停止" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("本次运行已取消");
    expect(screen.getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      `/runs/${RUN_ID}`,
    );
    expect(screen.queryByText("secret abort body")).not.toBeInTheDocument();
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("does not link a synthetic terminal run identity or event id", async () => {
    const user = userEvent.setup();
    const syntheticRunId = "55555555-5555-4555-8555-555555555555";
    const syntheticEventId = "66666666-6666-4666-8666-666666666666";
    health.mockResolvedValue(onlineHealth);
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(
        runEvent(syntheticEventId, "run.failed", {
          run_id: syntheticRunId,
          status: "failed",
          error: { code: "internal_error", message: "运行失败", stage: "run" },
          data: { trace_available: false },
        }),
      );
    });
    renderPage();

    await screen.findByText("服务在线");
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "触发前置失败");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("运行失败");
    expect(screen.queryByRole("link", { name: "查看链路" })).not.toBeInTheDocument();
    expect(screen.queryByText(syntheticRunId)).not.toBeInTheDocument();
    expect(screen.queryByText(syntheticEventId)).not.toBeInTheDocument();
  });

  it("keeps a trace link for a persisted failed Run", async () => {
    const user = userEvent.setup();
    health.mockResolvedValue(onlineHealth);
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(
        runEvent("cccccccc-cccc-4ccc-8ccc-cccccccccccc", "run.failed", {
          status: "failed",
          error: { code: "internal_error", message: "运行失败", stage: "run" },
          data: { trace_available: true },
        }),
      );
    });
    renderPage();

    await screen.findByText("服务在线");
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "触发运行失败");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("运行失败");
    expect(screen.getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      `/runs/${RUN_ID}`,
    );
  });

  it("opens the read-only Skill drawer from the page", async () => {
    const user = userEvent.setup();
    health.mockResolvedValue(onlineHealth);
    skills.mockResolvedValue({ items: [] });
    renderPage();

    await user.click(screen.getByRole("button", { name: "查看 Skill" }));
    expect(await screen.findByRole("dialog", { name: "可用 Skill" })).toBeInTheDocument();
    expect(screen.getByText("暂无可展示的 Skill")).toBeInTheDocument();
  });

  it("aborts health loading on unmount", async () => {
    health.mockImplementation(() => new Promise(() => undefined));
    const view = renderPage();
    await waitFor(() => expect(health).toHaveBeenCalled());
    const signal = health.mock.calls[0]?.[0];
    view.unmount();

    expect(signal?.aborted).toBe(true);
  });

  it("mounts the real page through the production route configuration", async () => {
    health.mockResolvedValue(onlineHealth);
    const router = createMemoryRouter(appRoutes, { initialEntries: ["/agents/fetch"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByLabelText("取数对话区")).toBeInTheDocument();
    expect(screen.queryByText("取数交互将在后续任务中接入。")).not.toBeInTheDocument();
  });
});
