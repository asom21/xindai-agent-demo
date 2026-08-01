/// <reference types="node" />

import { render, screen, waitFor } from "@testing-library/react";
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

  it("renders the fetch workspace skeleton with read-only model and disabled next-step chat", async () => {
    health.mockResolvedValue(onlineHealth);
    renderPage();

    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回首页" })).toHaveAttribute("href", "/");
    expect(screen.getByLabelText("测试 JSON 与 Thinking 设置")).toBeInTheDocument();
    expect(screen.getByLabelText("取数对话区")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "测试 JSON" })).toHaveValue("[]");
    expect(screen.getByRole("button", { name: "中" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: "消息输入（下一步接入）" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "发送（下一步接入）" })).toBeDisabled();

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
    expect(screen.getByRole("textbox", { name: "消息输入（下一步接入）" })).toBeDisabled();
  });

  it("reports online but unconfigured model without pretending it can run", async () => {
    health.mockResolvedValue({ ...onlineHealth, model_configured: false });
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent("模型未配置");
    expect(screen.getByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(run).not.toHaveBeenCalled();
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
