import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL } from "../api/http";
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
});
