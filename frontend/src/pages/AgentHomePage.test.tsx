import { act, render, screen, waitFor } from "@testing-library/react";
import {
  createMemoryRouter,
  MemoryRouter,
  RouterProvider,
} from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL } from "../api/http";
import { appRoutes } from "../app/routes";
import { AgentHomePage } from "./AgentHomePage";

const catalog = {
  model: "deepseek-v4-flash",
  items: [
    {
      id: "fetch",
      name: "取数 Agent",
      status: "available",
      route: "/agents/fetch",
    },
    {
      id: "analysis",
      name: "分析 Agent",
      status: "coming_soon",
      route: null,
    },
    {
      id: "report",
      name: "报告 Agent",
      status: "coming_soon",
      route: null,
    },
  ],
};

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const renderPage = () =>
  render(
    <MemoryRouter>
      <AgentHomePage />
    </MemoryRouter>,
  );

const renderRoute = (initialEntry: string) => {
  const router = createMemoryRouter(appRoutes, { initialEntries: [initialEntry] });
  return render(<RouterProvider router={router} />);
};

const rgb = (hex: string): [number, number, number] => [
  Number.parseInt(hex.slice(1, 3), 16),
  Number.parseInt(hex.slice(3, 5), 16),
  Number.parseInt(hex.slice(5, 7), 16),
];

const relativeLuminance = (hex: string): number => {
  const channels = rgb(hex).map((value) => {
    const normalized = value / 255;
    return normalized <= 0.04045
      ? normalized / 12.92
      : ((normalized + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
};

const contrastRatio = (foreground: string, background: string): number => {
  const first = relativeLuminance(foreground);
  const second = relativeLuminance(background);
  const lighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (lighter + 0.05) / (darker + 0.05);
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AgentHomePage", () => {
  it("成功加载目录后展示三个独立 Agent，且只开放取数入口", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(catalog));
    vi.stubGlobal("fetch", fetchMock);

    renderPage();

    expect(
      screen.getByRole("heading", { name: "选择一个独立 Agent 开始工作" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();

    expect(
      await screen.findByRole("link", { name: "进入取数 Agent" }),
    ).toHaveAttribute("href", "/agents/fetch");
    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "分析 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "报告 Agent" })).toBeInTheDocument();
    expect(screen.getAllByText("即将支持")).toHaveLength(2);
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/agents`,
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/agents");
    expect(String(fetchMock.mock.calls[0]?.[0])).not.toContain("localhost");
  });

  it("加载期间不提供可操作入口，成功后才启用取数 Agent", async () => {
    let resolveRequest!: (response: Response) => void;
    const fetchMock = vi.fn().mockReturnValue(
      new Promise<Response>((resolve) => {
        resolveRequest = resolve;
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderPage();

    expect(screen.getByRole("status")).toHaveTextContent("正在连接 Agent 服务");
    expect(screen.queryByRole("link")).not.toBeInTheDocument();

    await act(async () => {
      resolveRequest(jsonResponse(catalog));
    });

    expect(
      await screen.findByRole("link", { name: "进入取数 Agent" }),
    ).toHaveAttribute("href", "/agents/fetch");
  });

  it("目录有效但取数 Agent 未开放时不提供链接", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({
          ...catalog,
          items: catalog.items.map((item) =>
            item.id === "fetch"
              ? { ...item, status: "coming_soon", route: null }
              : item,
          ),
        }),
      ),
    );

    renderPage();

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Agent 服务已连接"),
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("暂不可用")).toBeInTheDocument();
  });

  it.each([
    ["网络失败", () => Promise.reject(new TypeError("network down"))],
    ["非 2xx", () => Promise.resolve(jsonResponse({ error: {} }, 503))],
    [
      "畸形目录",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: catalog.items.map((item) =>
              item.id === "fetch"
                ? { ...item, route: "http://localhost:8000/unsafe" }
                : item,
            ),
          }),
        ),
    ],
    [
      "目录缺少合法 model",
      () => Promise.resolve(jsonResponse({ ...catalog, model: 42 })),
    ],
    [
      "目录 model 只有空白字符",
      () => Promise.resolve(jsonResponse({ ...catalog, model: "   " })),
    ],
    [
      "目录没有恰好包含三个唯一 Agent",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: [catalog.items[0], catalog.items[0], catalog.items[2]],
          }),
        ),
    ],
    [
      "目录错误宣称未开放产品可用",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: catalog.items.map((item) =>
              item.id === "analysis" ? { ...item, status: "available" } : item,
            ),
          }),
        ),
    ],
    [
      "目录包含错误的固定 Agent 名称",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: catalog.items.map((item) =>
              item.id === "fetch" ? { ...item, name: "任意 Agent" } : item,
            ),
          }),
        ),
    ],
    [
      "目录包含额外字段",
      () => Promise.resolve(jsonResponse({ ...catalog, unexpected: true })),
    ],
    [
      "Agent 描述包含额外字段",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: catalog.items.map((item) =>
              item.id === "analysis" ? { ...item, unexpected: true } : item,
            ),
          }),
        ),
    ],
    [
      "model 超出公开长度限制",
      () => Promise.resolve(jsonResponse({ ...catalog, model: "模".repeat(201) })),
    ],
    [
      "Agent 名称超出公开长度限制",
      () =>
        Promise.resolve(
          jsonResponse({
            ...catalog,
            items: catalog.items.map((item) =>
              item.id === "report" ? { ...item, name: "报".repeat(101) } : item,
            ),
          }),
        ),
    ],
  ])("%s 时保留静态产品信息并禁用所有动作", async (_caseName, response) => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(response));

    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Agent 服务暂时离线，请稍后重试",
    );
    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "分析 Agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "报告 Agent" })).toBeInTheDocument();
    expect(screen.getByText(/识别企业财务报表、交易流水与经营材料/)).toBeInTheDocument();
    expect(screen.getByText(/围绕已提供的信贷材料开展独立分析/)).toBeInTheDocument();
    expect(screen.getByText(/根据明确输入生成专业信贷报告/)).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  });

  it("组件卸载时取消请求，AbortError 不显示为离线错误", async () => {
    let requestSignal: AbortSignal | undefined;
    const fetchMock = vi.fn().mockImplementation(
      (_input: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          requestSignal = init?.signal ?? undefined;
          requestSignal?.addEventListener(
            "abort",
            () => reject(new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const view = renderPage();

    await waitFor(() => expect(requestSignal).toBeDefined());
    view.unmount();
    await act(async () => Promise.resolve());

    expect(requestSignal?.aborted).toBe(true);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("使用生产应用的同一份路由配置挂载首页、真实取数页和真实链路页", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(catalog)));

    const home = renderRoute("/");
    expect(
      await screen.findByRole("heading", { name: "选择一个独立 Agent 开始工作" }),
    ).toBeInTheDocument();
    home.unmount();

    const fetchRoute = renderRoute("/agents/fetch");
    expect(screen.getByRole("heading", { name: "取数 Agent" })).toBeInTheDocument();
    expect(screen.getByLabelText("取数对话区")).toBeInTheDocument();
    expect(screen.queryByText("取数交互将在后续任务中接入。")).not.toBeInTheDocument();
    fetchRoute.unmount();

    const runRoute = renderRoute("/runs/run-1");
    expect(screen.getByRole("heading", { name: "运行链路" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("运行标识无效，无法加载链路");
    expect(screen.queryByText("运行详情将在后续任务中接入。")).not.toBeInTheDocument();
    runRoute.unmount();

    const fallback = renderRoute("/missing-route");
    expect(
      await screen.findByRole("heading", { name: "选择一个独立 Agent 开始工作" }),
    ).toBeInTheDocument();
    fallback.unmount();
  });

  it("小字号服务状态和可用徽章在实际背景上达到 WCAG AA 对比度", () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(catalog)));
    const view = renderPage();
    const root = view.container.querySelector<HTMLElement>(".agent-home");
    expect(root).not.toBeNull();
    const styleVariable = (name: string) =>
      root?.style.getPropertyValue(`--${name}`).trim() ?? "";
    const serviceBackground = styleVariable("agent-service-background");

    for (const variableName of [
      "agent-status-loading",
      "agent-status-online",
      "agent-status-offline",
    ]) {
      expect(contrastRatio(styleVariable(variableName), serviceBackground)).toBeGreaterThanOrEqual(
        4.5,
      );
    }

    expect(
      contrastRatio(
        styleVariable("agent-badge-available-text"),
        styleVariable("agent-badge-available-background"),
      ),
    ).toBeGreaterThanOrEqual(4.5);
  });
});
