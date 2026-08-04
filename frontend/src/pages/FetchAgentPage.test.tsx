/// <reference types="node" />

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/http";
import {
  fetchHealthStatus,
  fetchSkillCatalog,
  fetchTestCase,
  fetchTestCaseCatalog,
  normalizeRunEventEnvelope,
  openFetchRun,
} from "../features/fetch-agent/services/fetchAgentApi";
import type {
  FetchBusinessResult,
  RunEvent,
  UsageSnapshot,
} from "../features/fetch-agent/types";
import { FetchAgentPage } from "./FetchAgentPage";

const fetchAgentStyles = readFileSync("src/styles/fetch-agent.css", "utf8");

vi.mock("../features/fetch-agent/services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../features/fetch-agent/services/fetchAgentApi")>()),
  fetchHealthStatus: vi.fn(),
  fetchSkillCatalog: vi.fn(),
  fetchTestCaseCatalog: vi.fn(),
  fetchTestCase: vi.fn(),
  openFetchRun: vi.fn(),
}));

const health = vi.mocked(fetchHealthStatus);
const skills = vi.mocked(fetchSkillCatalog);
const testCaseCatalog = vi.mocked(fetchTestCaseCatalog);
const testCase = vi.mocked(fetchTestCase);
const run = vi.mocked(openFetchRun);

const onlineHealth = {
  status: "ok" as const,
  model_configured: true,
  model: "deepseek-v4-flash",
  skill_count: 6,
  storage: "memory" as const,
  streaming: {
    heartbeat_interval_ms: 5_000,
    stale_after_ms: 20_000,
  },
};
const catalog = {
  items: [{
    id: "balance-sheet",
    name: "资产负债表",
    description: "结构化资产负债表测试材料",
    char_count: 5,
  }],
};
const content = {
  id: "balance-sheet",
  name: "资产负债表",
  content: "原始材料📄",
};
const RUN_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";

const usage = (): UsageSnapshot => ({
  requests: 2,
  tool_calls: 1,
  input_tokens: 120,
  output_tokens: 30,
  cache_read_tokens: 10,
  cache_write_tokens: 4,
  total_tokens: 150,
});
const result: FetchBusinessResult = "## 提取完成\n\n- 经营稳定";

const event = (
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
  event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "run.started", {
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: onlineHealth.model,
      requested_thinking: "low",
      effective_thinking: "low",
    },
  });

const decisionEvent = (): RunEvent =>
  event("dddddddd-dddd-4ddd-8ddd-dddddddddddd", "decision.completed", {
    stage: "intent",
    status: "completed",
    data: {
      decision: {
        decision: "route",
        intent: {
          document_type: "Balance_Sheet",
          tag: "",
        },
      },
    },
  });

const completedEvent = (): RunEvent =>
  event("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "run.completed", {
    status: "completed",
    usage_delta: usage(),
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: onlineHealth.model,
      requested_thinking: "low",
      effective_thinking: "low",
      model_request_count: 2,
      run_count: 2,
      duration_ms: 1530,
      result_format: "text",
      result,
    },
  });

const truncatedCompletedEvent = (): RunEvent => {
  const terminal = completedEvent();
  (terminal.data as unknown as Record<string, unknown>).warnings = [{
    code: "model_output_truncated",
    message: "模型输出达到长度上限，结果可能不完整",
    stage: "extraction",
  }];
  return terminal;
};

const renderPage = () => render(<MemoryRouter><FetchAgentPage /></MemoryRouter>);

beforeEach(() => {
  health.mockResolvedValue(onlineHealth);
  testCaseCatalog.mockResolvedValue(catalog);
  testCase.mockResolvedValue(content);
  skills.mockResolvedValue({ items: [] });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("FetchAgentPage", () => {
  it("loads only the catalog and starts without a hidden selected case", async () => {
    renderPage();

    expect(await screen.findByRole("button", { name: /选择测试案例/ })).toHaveTextContent("0 个字符");
    expect(testCaseCatalog).toHaveBeenCalledTimes(1);
    expect(testCase).not.toHaveBeenCalled();
    expect(screen.queryByRole("textbox", { name: "测试 JSON" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "深度思考" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("button", { name: "普通思考" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Skill 配置" })).toHaveAttribute(
      "href",
      "/ops/skills",
    );
    expect(screen.getByText(/提交完整材料即可开始；系统会先识别材料类型/)).toHaveTextContent(
      /再按需加载对应 Skill，\s*生成 Skill 约定的 JSON、Markdown 或文本结果。/,
    );
    expect(fetchAgentStyles).toMatch(/\.fetch-agent-layout\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/s);
    expect(fetchAgentStyles).toMatch(/\.fetch-agent-page\s*\{[^}]*width:\s*min\(900px,\s*100%\)/s);
    expect(fetchAgentStyles).toMatch(
      /\.fetch-agent-chat\s*\{[^}]*height:\s*clamp\(560px,\s*calc\(100dvh - 200px\),\s*700px\)/s,
    );
    expect(fetchAgentStyles).toMatch(
      /\.fetch-agent-chat__body\s*\{[^}]*min-height:\s*0;[^}]*overflow-x:\s*hidden;[^}]*overflow-y:\s*auto/s,
    );
    expect(fetchAgentStyles).toMatch(/@media \(max-width:\s*680px\)[\s\S]*\.test-case-dialog__body\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
    expect(fetchAgentStyles).toMatch(
      /\.test-case-dialog__search:focus-within\s*\{[^}]*outline:\s*3px solid var\(--color-primary\)[^}]*outline-offset:\s*3px/s,
    );
  });

  it("marks a used case copy as modified and canceling a later dialog edit does not change it", async () => {
    const user = userEvent.setup();
    renderPage();
    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });

    await user.click(caseButton);
    await user.click(screen.getByRole("button", { name: /资产负债表/ }));
    const editor = await screen.findByRole("textbox", { name: "案例正文" });
    await user.clear(editor);
    await user.type(editor, "临时修改📄");
    await user.click(screen.getByRole("button", { name: "使用此输入" }));
    expect(caseButton).toHaveTextContent("已修改");
    expect(caseButton).toHaveTextContent("5 个字符");
    expect(screen.getByRole("textbox", { name: "消息输入" })).toHaveValue("临时修改📄");
    expect(run).not.toHaveBeenCalled();

    await user.click(caseButton);
    await user.clear(screen.getByRole("textbox", { name: "案例正文" }));
    await user.type(screen.getByRole("textbox", { name: "案例正文" }), "不应采用");
    await user.click(screen.getByRole("button", { name: "取消" }));
    expect(caseButton).toHaveTextContent("5 个字符");
  });

  it("traps keyboard focus inside the case dialog and restores the case entry after Escape", async () => {
    const user = userEvent.setup();
    renderPage();
    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });
    const composer = screen.getByRole("textbox", { name: "消息输入" });

    await user.click(caseButton);
    const dialog = screen.getByRole("dialog", { name: "选择测试案例" });
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));
    for (let index = 0; index < 18; index += 1) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    expect(composer).not.toHaveFocus();
    await user.keyboard("{Enter}");
    expect(run).not.toHaveBeenCalled();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "选择测试案例" })).not.toBeInTheDocument();
    expect(caseButton).toHaveFocus();
  });

  it("sends only the visible composer text and clears the selected case", async () => {
    const user = userEvent.setup();
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(decisionEvent());
      onEvent(completedEvent());
    });
    renderPage();
    await screen.findByText("服务在线");
    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });

    await user.click(caseButton);
    await user.click(screen.getByRole("button", { name: /资产负债表/ }));
    await user.click(await screen.findByRole("button", { name: "使用此输入" }));
    expect(screen.getByRole("textbox", { name: "消息输入" })).toHaveValue("原始材料📄");
    await user.click(screen.getByRole("button", { name: "发送" }));
    expect(run.mock.calls[0]?.[0]).toEqual({
      message: "原始材料📄",
      thinking_level: "low",
    });
    expect(screen.getByRole("textbox", { name: "消息输入" })).toHaveValue("");
    expect(caseButton).toHaveTextContent("选择测试案例");

    await user.click(screen.getByRole("button", { name: "深度思考" }));
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "第二轮");
    await user.click(screen.getByRole("button", { name: "发送" }));
    expect(run.mock.calls[1]?.[0]).toEqual({
      conversation_id: CONVERSATION_ID,
      message: "第二轮",
      thinking_level: "high",
    });
  });

  it("allows 50001+ Unicode characters and shows only the current count", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(completedEvent());
    });
    renderPage();
    await screen.findByText("服务在线");
    await screen.findByRole("button", { name: /选择测试案例/ });
    const composer = screen.getByRole("textbox", { name: "消息输入" });
    const send = screen.getByRole("button", { name: "发送" });

    fireEvent.change(composer, { target: { value: "📄".repeat(50_001) } });
    expect(screen.getAllByText("50001 个字符")).toHaveLength(2);
    expect(screen.queryByText(/不能超过/)).not.toBeInTheDocument();
    expect(send).toBeEnabled();
    fireEvent.click(send);
    expect(run.mock.calls[0]?.[0].message).toHaveLength(100_002);
  });

  it("routes ordinary conversation through other and Run2", async () => {
    const user = userEvent.setup();
    testCaseCatalog.mockResolvedValue({ items: [] });
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(event("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", "decision.completed", {
        stage: "intent",
        status: "completed",
        data: {
          decision: {
            decision: "route",
            intent: { document_type: "other", tag: "" },
          },
        },
      }));
      onEvent(event("cccccccc-cccc-4ccc-8ccc-cccccccccccc", "run.completed", {
        status: "completed",
        usage_delta: usage(),
        data: {
          trace_available: true,
          conversation_id: CONVERSATION_ID,
          model: onlineHealth.model,
          requested_thinking: "low",
          effective_thinking: "low",
          model_request_count: 2,
          run_count: 2,
          duration_ms: 300,
          result_format: "text",
          result: "已识别但暂不支持 other。",
        },
      }));
    });
    renderPage();
    await screen.findByRole("button", { name: /选择测试案例/ });

    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "你好");
    const send = screen.getByRole("button", { name: "发送" });
    expect(send).toBeEnabled();
    await user.click(send);

    expect(run.mock.calls[0]?.[0]).toEqual({
      message: "你好",
      thinking_level: "low",
    });
    expect(within(await screen.findByLabelText("对话历史")).getByText("已识别但暂不支持 other。")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "取数结果" })).not.toBeInTheDocument();
  });

  it("shows a normalized backend cancellation as cancelled instead of failed", async () => {
    const user = userEvent.setup();
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      const cancelled = event(
        "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
        "run.failed",
        {
          status: "cancelled",
          usage_delta: usage(),
          error: {
            code: "client_disconnected",
            message: "客户端已断开",
            stage: "run",
          },
          data: {
            trace_available: true,
            model_request_count: 2,
            run_count: 1,
            duration_ms: 420,
          },
        },
      );
      const normalized = normalizeRunEventEnvelope({
        id: cancelled.event_id,
        type: cancelled.event_type,
        data: cancelled,
      });
      expect(normalized).not.toBeNull();
      onEvent(normalized!);
    });
    renderPage();
    await screen.findByText("服务在线");
    await screen.findByRole("button", { name: /选择测试案例/ });

    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "取消链路");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(
      await screen.findByRole("button", { name: "处理已取消" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /处理失败/ })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("客户端已断开");
  });

  it("disables the case entry and deep thinking toggle during a run", async () => {
    const user = userEvent.setup();
    run.mockImplementation(
      (_request, onEvent, signal) => new Promise<void>((_resolve, reject) => {
        onEvent(startedEvent());
        signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
      }),
    );
    renderPage();
    await screen.findByText("服务在线");
    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "开始运行");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(caseButton).toBeDisabled();
    expect(screen.getByRole("button", { name: "深度思考" })).toBeDisabled();
  });

  it("shows a safe backend preflight error without a timeline, metrics, or trace link", async () => {
    const user = userEvent.setup();
    run.mockRejectedValue(
      new ApiError("invalid_run_request", "运行请求无效", 422, "run"),
    );
    renderPage();
    await screen.findByText("服务在线");
    await screen.findByRole("button", { name: /选择测试案例/ });
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "触发前置失败");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("运行请求无效");
    expect(screen.queryByRole("region", { name: "执行过程" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "运行信息" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "查看链路" })).not.toBeInTheDocument();
    expect(within(screen.getByLabelText("对话历史")).getByText("触发前置失败")).toBeInTheDocument();
  });

  it("renders real streamed process, result, usage and trace after SSE begins", async () => {
    const user = userEvent.setup();
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(decisionEvent());
      onEvent(completedEvent());
    });
    renderPage();
    await screen.findByText("服务在线");
    await screen.findByRole("button", { name: /选择测试案例/ });
    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "提取");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(await screen.findByRole("region", { name: "执行过程" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "意图识别结果" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /意图识别结果/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByText("Balance_Sheet")).toBeInTheDocument();
    expect(within(screen.getByLabelText("对话历史")).getByRole("heading", { name: "提取完成" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "取数结果" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "运行信息" })).not.toBeInTheDocument();
    const timeline = screen.getByRole("region", { name: "执行过程" });
    expect(within(timeline).getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      `/runs/${RUN_ID}`,
    );
  });

  it("renders a terminal truncation warning inside the Agent message", async () => {
    const user = userEvent.setup();
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(startedEvent());
      onEvent(truncatedCompletedEvent());
    });
    renderPage();
    await screen.findByRole("button", { name: /选择测试案例/ });

    await user.type(screen.getByRole("textbox", { name: "消息输入" }), "长材料");
    await user.click(screen.getByRole("button", { name: "发送" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "模型输出达到长度上限，结果可能不完整",
    );
  });

  it("allows custom input when catalog loading fails", async () => {
    const user = userEvent.setup();
    testCaseCatalog.mockRejectedValue(new Error("SECRET-CATALOG"));
    renderPage();

    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });
    await user.click(caseButton);
    expect(await screen.findByRole("dialog", { name: "选择测试案例" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("测试案例目录加载失败");
    expect(screen.queryByText("SECRET-CATALOG")).not.toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "案例正文" }), "自定义内容");
    await user.click(screen.getByRole("button", { name: "使用此输入" }));
    expect(caseButton).toHaveTextContent("5 个字符");
    await user.click(caseButton);
    expect(screen.getByRole("alert")).toHaveTextContent("测试案例目录加载失败");
  });

  it("loads a chosen catalog case on demand without a default body request", async () => {
    const user = userEvent.setup();
    testCaseCatalog.mockResolvedValue({
      items: [
        ...catalog.items,
        {
          id: "bank-statement",
          name: "银行流水",
          description: "账户交易明细",
          char_count: 4,
        },
      ],
    });
    testCase.mockResolvedValue({
      id: "bank-statement",
      name: "银行流水",
      content: "流水正文",
    });
    renderPage();

    const caseButton = await screen.findByRole("button", { name: /选择测试案例/ });
    expect(testCase).not.toHaveBeenCalled();
    await user.click(caseButton);
    await user.click(screen.getByRole("button", { name: /银行流水/ }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "案例正文" })).toHaveValue("流水正文"));
    expect(testCase).toHaveBeenCalledTimes(1);
    expect(testCase).toHaveBeenCalledWith("bank-statement", expect.any(AbortSignal));
    await user.click(screen.getByRole("button", { name: "使用此输入" }));

    expect(caseButton).toHaveTextContent("银行流水");
    expect(screen.getByRole("textbox", { name: "消息输入" })).toHaveValue("流水正文");
  });

  it("opens the read-only Skill drawer from the header", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("button", { name: "查看 Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "可用 Skill" });
    expect(within(dialog).getByText("暂无可展示的 Skill")).toBeInTheDocument();
  });
});
