import { act, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/http";
import { appRoutes } from "../app/routes";
import { fetchRunTrace } from "../features/fetch-agent/services/fetchAgentApi";
import type {
  RunEvent,
  RunRecordResponse,
  UsageSnapshot,
} from "../features/fetch-agent/types";

vi.mock("../features/fetch-agent/services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("../features/fetch-agent/services/fetchAgentApi")
  >()),
  fetchRunTrace: vi.fn(),
}));

const loadTrace = vi.mocked(fetchRunTrace);

const RUN_ID = "11111111-1111-4111-8111-111111111111";
const SECOND_RUN_ID = "22222222-2222-4222-8222-222222222222";
const CONVERSATION_ID = "33333333-3333-4333-8333-333333333333";

const usage = (overrides: Partial<UsageSnapshot> = {}): UsageSnapshot => ({
  requests: 0,
  tool_calls: 0,
  input_tokens: 0,
  output_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  total_tokens: 0,
  ...overrides,
});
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
  message: "SECRET-RAW-CHAIN-MESSAGE",
  ...overrides,
});

const sampleTrace = (overrides: Partial<RunRecordResponse> = {}): RunRecordResponse => ({
  run_id: RUN_ID,
  conversation_id: CONVERSATION_ID,
  status: "completed",
  started_at: "2026-08-01T08:00:00Z",
  duration_ms: 1530,
  requested_thinking: "high",
  effective_thinking: "low",
  model_name: "deepseek-v4-flash",
  intent: {
    document_type: "Balance_Sheet",
    tags: [],
    confidence: 0.98,
    reason_summary: "SECRET-INTENT-REASON",
  },
  selected_skill_id: "balance-sheet-extraction",
  intent_stage: {
    name: "intent",
    status: "completed",
    duration_ms: 520,
    usage: usage({
      requests: 2,
      tool_calls: 1,
      input_tokens: 100,
      output_tokens: 20,
      cache_read_tokens: 10,
      cache_write_tokens: 5,
      total_tokens: 120,
    }),
  },
  extraction_stage: {
    name: "extraction",
    status: "completed",
    duration_ms: 860,
    usage: usage({
      requests: 2,
      tool_calls: 1,
      input_tokens: 150,
      output_tokens: 30,
      cache_read_tokens: 20,
      cache_write_tokens: 5,
      total_tokens: 180,
    }),
  },
  events: [
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1", "run.started", {
      data: {
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "high",
        effective_thinking: "low",
      },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2", "capability.loaded", {
      stage: "intent",
      status: "completed",
      data: { capability_id: "document-type-routing" },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3", "model.request.completed", {
      stage: "intent",
      status: "completed",
      usage_delta: usage({ requests: 1, input_tokens: 60, output_tokens: 10, total_tokens: 70 }),
      data: { model_request_count: 1 },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa4", "model.request.completed", {
      stage: "intent",
      status: "completed",
      usage_delta: usage({ requests: 1, tool_calls: 1, input_tokens: 40, output_tokens: 10, cache_read_tokens: 10, cache_write_tokens: 5, total_tokens: 50 }),
      data: { model_request_count: 2 },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa5", "skill.selected", {
      stage: "router",
      status: "completed",
      data: { skill_id: "balance-sheet-extraction" },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa6", "capability.loaded", {
      stage: "extraction",
      status: "completed",
      data: { capability_id: "balance-sheet-extraction" },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa7", "model.request.completed", {
      stage: "extraction",
      status: "completed",
      usage_delta: usage({ requests: 1, input_tokens: 90, output_tokens: 15, total_tokens: 105 }),
      data: { model_request_count: 3 },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa8", "model.request.completed", {
      stage: "extraction",
      status: "completed",
      usage_delta: usage({ requests: 1, tool_calls: 1, input_tokens: 60, output_tokens: 15, cache_read_tokens: 20, cache_write_tokens: 5, total_tokens: 75 }),
      data: { model_request_count: 4 },
    }),
    event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa10", "run.completed", {
      status: "completed",
      usage_delta: usage({
        requests: 4,
        tool_calls: 2,
        input_tokens: 250,
        output_tokens: 50,
        cache_read_tokens: 30,
        cache_write_tokens: 10,
        total_tokens: 300,
      }),
      data: {
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "high",
        effective_thinking: "low",
        model_request_count: 4,
        run_count: 2,
        duration_ms: 1530,
        result_format: "text",
        result: "SECRET-COMPLETE-DOCUMENT-PAYLOAD",
      },
    }),
  ],
  usage: usage({
    requests: 4,
    tool_calls: 2,
    input_tokens: 250,
    output_tokens: 50,
    cache_read_tokens: 30,
    cache_write_tokens: 10,
    total_tokens: 300,
  }),
  trace_id: "1".repeat(32),
  span_id: "2".repeat(16),
  logfire_url: `https://logfire.example/runs/${RUN_ID}`,
  error: null,
  ...overrides,
});

const renderTraceRoute = (runId = RUN_ID) => {
  const router = createMemoryRouter(appRoutes, {
    initialEntries: [`/runs/${runId}`],
  });
  return {
    router,
    ...render(<RouterProvider router={router} />),
  };
};

afterEach(() => {
  vi.clearAllMocks();
});

describe("RunTracePage", () => {
  it("通过生产路由展示两次 Run、Python 阶段、Capability、模型请求与 Usage", async () => {
    loadTrace.mockResolvedValue(sampleTrace());

    renderTraceRoute();

    expect(await screen.findByRole("heading", { name: "Run 1 · 意图识别" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "运行链路" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "2 次 Run 与 Python 阶段" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Python Router" })).toBeInTheDocument();
    const routerStep = screen.getByRole("heading", { name: "Python Router" }).closest("article");
    expect(routerStep).not.toBeNull();
    expect(within(routerStep!).getByText("已执行")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Run 2 · 结构化提取" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Python validation" })).not.toBeInTheDocument();
    expect(screen.getByText("document-type-routing")).toBeInTheDocument();
    expect(screen.getAllByText("balance-sheet-extraction").length).toBeGreaterThan(0);
    expect(screen.getByText("模型请求 1")).toBeInTheDocument();
    expect(screen.getByText("模型请求 4")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "输入 Token" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "输出 Token" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "总 Token" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "校验结果" })).not.toBeInTheDocument();
    expect(screen.getByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByText("high")).toBeInTheDocument();
    expect(screen.getByText("low")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回取数页" })).toHaveAttribute("href", "/agents/fetch");
    expect(screen.queryByText("SECRET-RAW-CHAIN-MESSAGE")).not.toBeInTheDocument();
    expect(screen.queryByText("SECRET-INTENT-REASON")).not.toBeInTheDocument();
    expect(screen.queryByText("SECRET-COMPLETE-DOCUMENT-PAYLOAD")).not.toBeInTheDocument();
    expect(loadTrace).toHaveBeenCalledTimes(1);
    expect(loadTrace).toHaveBeenCalledWith(RUN_ID, expect.any(AbortSignal));
  });

  it("一次直接回答只展示真实链路、Usage，并明确未进入提取", async () => {
    const oneRun = sampleTrace();
    const runStarted = oneRun.events.find(
      (current) => current.event_type === "run.started",
    );
    const intentCapability = oneRun.events.find(
      (current) =>
        current.event_type === "capability.loaded" && current.stage === "intent",
    );
    const intentRequest = oneRun.events.find(
      (current) =>
        current.event_type === "model.request.completed" && current.stage === "intent",
    );
    expect(runStarted).toBeDefined();
    expect(intentCapability).toBeDefined();
    expect(intentRequest).toBeDefined();
    oneRun.extraction_stage = null;
    oneRun.usage = oneRun.intent_stage?.usage ?? usage();
    oneRun.events = [
      runStarted!,
      intentCapability!,
      intentRequest!,
      event("dddddddd-dddd-4ddd-8ddd-dddddddddddd", "direct_answer.completed", {
        timestamp: "2026-08-01T08:00:01Z",
        stage: "router",
        status: "completed",
        message: "已生成直接回复",
      }),
      event("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", "run.completed", {
        timestamp: "2026-08-01T08:00:02Z",
        status: "completed",
        usage_delta: oneRun.usage,
        data: {
          trace_available: true,
          conversation_id: CONVERSATION_ID,
          model: "deepseek-v4-flash",
          requested_thinking: "high",
          effective_thinking: "low",
          model_request_count: 2,
          run_count: 1,
          duration_ms: 900,
          result_format: "text",
          result: {
            result_type: "direct_answer",
            reason: "unsupported_material",
            answer: "当前材料类型尚未配置取数 Skill。",
            detected_document_type: "Balance_Sheet",
          },
        },
      }),
    ];
    loadTrace.mockResolvedValue(oneRun);
    renderTraceRoute();

    expect(
      await screen.findByRole("heading", { name: "1 次 Run 与 Python 阶段" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Run 1 · 意图识别" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Run 2 · 结构化提取" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Python validation" })).not.toBeInTheDocument();
    const routerStep = screen.getByRole("heading", { name: "Python Router" }).closest("article");
    expect(routerStep).not.toBeNull();
    expect(within(routerStep!).getByText("直接回复")).toBeInTheDocument();
    expect(within(routerStep!).getByText("无需材料识别")).toBeInTheDocument();
    expect(within(routerStep!).getByText("未进入提取")).toBeInTheDocument();
    expect(within(routerStep!).queryByText("Balance_Sheet")).not.toBeInTheDocument();
    expect(within(routerStep!).queryByText("balance-sheet-extraction")).not.toBeInTheDocument();
    expect(screen.queryByRole("rowheader", { name: "Run 2 · 结构化提取" })).not.toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Run 1 与运行总计的 Usage 对比" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "校验结果" })).not.toBeInTheDocument();
    expect(screen.queryByText("当前运行没有校验记录。")).not.toBeInTheDocument();
  });

  it("缺少权威 Run 数时使用中性标题", async () => {
    const unknownRunCount = sampleTrace();
    unknownRunCount.events = unknownRunCount.events.map((current) => {
      if (current.event_type !== "run.completed") {
        return current;
      }
      const data = { ...current.data };
      delete data.run_count;
      return { ...current, data };
    });
    loadTrace.mockResolvedValue(unknownRunCount);
    renderTraceRoute();

    expect(
      await screen.findByRole("heading", { name: "Run 与 Python 阶段" }),
    ).toBeInTheDocument();
  });

  it("按记录状态和时间选择权威终态，不受数组乱序或冲突终态影响", async () => {
    const trace = sampleTrace();
    const completed = trace.events.find(
      (current) => current.event_type === "run.completed",
    );
    expect(completed).toBeDefined();
    trace.events = [
      ...trace.events.filter((current) => current.event_type !== "run.completed"),
      {
        ...completed!,
        timestamp: "2026-08-01T08:00:05Z",
        data: { ...completed!.data, run_count: 2 },
      },
      event("ffffffff-ffff-4fff-8fff-ffffffffffff", "run.failed", {
        timestamp: "2026-08-01T08:00:09Z",
        status: "failed",
        data: { run_count: 1 },
      }),
    ];
    loadTrace.mockResolvedValue(trace);
    renderTraceRoute();

    expect(
      await screen.findByRole("heading", { name: "2 次 Run 与 Python 阶段" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Run 2 · 结构化提取" })).toBeInTheDocument();
  });

  it("记录状态没有匹配终态时按 timestamp 选择最新终态", async () => {
    const trace = sampleTrace({ status: "running" });
    const completed = trace.events.find(
      (current) => current.event_type === "run.completed",
    );
    expect(completed).toBeDefined();
    trace.events = [
      event("ffffffff-ffff-4fff-8fff-ffffffffffff", "run.failed", {
        timestamp: "2026-08-01T08:00:09Z",
        status: "failed",
        data: { run_count: 1 },
      }),
      {
        ...completed!,
        timestamp: "2026-08-01T08:00:05Z",
        data: { ...completed!.data, run_count: 2 },
      },
    ];
    loadTrace.mockResolvedValue(trace);
    renderTraceRoute();

    expect(
      await screen.findByRole("heading", { name: "1 次 Run 与 Python 阶段" }),
    ).toBeInTheDocument();
  });

  it("重复 event_id 按 timestamp 与原始顺序确定性 last-wins", async () => {
    const trace = sampleTrace();
    const terminal = trace.events.find(
      (current) => current.event_type === "run.completed",
    );
    expect(terminal).toBeDefined();
    trace.events = [
      {
        ...terminal!,
        timestamp: "2026-08-01T08:00:08Z",
        data: { ...terminal!.data, run_count: 1 },
      },
      {
        ...terminal!,
        timestamp: "2026-08-01T08:00:08Z",
        data: { ...terminal!.data, run_count: 2 },
      },
    ];
    loadTrace.mockResolvedValue(trace);
    renderTraceRoute();

    expect(
      await screen.findByRole("heading", { name: "2 次 Run 与 Python 阶段" }),
    ).toBeInTheDocument();
  });

  it("意图识别尚未完成时 Router 显示未执行而不是固定成功", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      status: "running",
      selected_skill_id: null,
      intent_stage: {
        name: "intent",
        status: "running",
        duration_ms: null,
        usage: usage(),
      },
      extraction_stage: null,
    }));

    renderTraceRoute();

    const heading = await screen.findByRole("heading", { name: "Python Router" });
    const routerStep = heading.closest("article");
    expect(routerStep).not.toBeNull();
    expect(within(routerStep!).getByText("未执行")).toBeInTheDocument();
    expect(within(routerStep!).queryByText("已执行")).not.toBeInTheDocument();
  });

  it("Router 已选择 Skill 后若该阶段公开失败仍显示失败状态", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      status: "failed",
      extraction_stage: null,
      error: {
        code: "skill_routing_failed",
        message: "未能选择可用 Skill",
        stage: "router",
      },
    }));

    renderTraceRoute();

    const heading = await screen.findByRole("heading", { name: "Python Router" });
    const routerStep = heading.closest("article");
    expect(routerStep).not.toBeNull();
    expect(within(routerStep!).getByText("失败")).toBeInTheDocument();
    expect(within(routerStep!).queryByText("已执行")).not.toBeInTheDocument();
  });

  it("Router 已选择 Skill 后若该阶段取消仍优先显示已取消", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      status: "cancelled",
      extraction_stage: null,
      error: {
        code: "client_disconnected",
        message: "客户端已断开",
        stage: "router",
      },
    }));

    renderTraceRoute();

    const heading = await screen.findByRole("heading", { name: "Python Router" });
    const routerStep = heading.closest("article");
    expect(routerStep).not.toBeNull();
    expect(within(routerStep!).getByText("已取消")).toBeInTheDocument();
    expect(within(routerStep!).queryByText("失败")).not.toBeInTheDocument();
  });

  it("仅对后端已验证的非空 Logfire URL 显示安全新窗口链接", async () => {
    loadTrace.mockResolvedValue(sampleTrace());
    const first = renderTraceRoute();

    const link = await screen.findByRole("link", { name: "在 Logfire 中查看" });
    expect(link).toHaveAttribute("href", `https://logfire.example/runs/${RUN_ID}`);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
    first.unmount();

    loadTrace.mockResolvedValue(sampleTrace({ logfire_url: null }));
    renderTraceRoute();
    expect(await screen.findByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "运行链路" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Logfire 中查看" })).not.toBeInTheDocument();
  });

  it("404 run_not_found 显示内存过期文案且不重试、不新建 Run", async () => {
    loadTrace.mockRejectedValue(new ApiError("run_not_found", "SECRET-NOT-FOUND", 404));

    renderTraceRoute();

    expect(await screen.findByRole("alert")).toHaveTextContent("该运行不存在或服务已重启");
    expect(screen.queryByText("SECRET-NOT-FOUND")).not.toBeInTheDocument();
    expect(loadTrace).toHaveBeenCalledTimes(1);
  });

  it("加载中展示状态，普通错误只展示固定安全文案与公开 code", async () => {
    let rejectRequest!: (reason: unknown) => void;
    loadTrace.mockReturnValue(new Promise((_resolve, reject) => {
      rejectRequest = reject;
    }));

    renderTraceRoute();
    expect(screen.getByRole("status")).toHaveTextContent("正在加载运行链路");

    await act(async () => {
      rejectRequest(new ApiError("temporarily_unavailable", "SECRET-EXCEPTION-PAYLOAD", 503));
    });

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("暂时无法加载运行链路，请稍后重试");
    expect(alert).toHaveTextContent("temporarily_unavailable");
    expect(alert).not.toHaveTextContent("SECRET-EXCEPTION-PAYLOAD");
  });

  it("卸载时中止请求且 AbortError 不形成错误回显", async () => {
    let signal: AbortSignal | undefined;
    loadTrace.mockImplementation((_runId, requestSignal) => {
      signal = requestSignal;
      return new Promise((_resolve, reject) => {
        requestSignal?.addEventListener(
          "abort",
          () => reject(new DOMException("SECRET-ABORT", "AbortError")),
          { once: true },
        );
      });
    });

    const view = renderTraceRoute();
    await waitFor(() => expect(signal).toBeDefined());
    view.unmount();
    await act(async () => Promise.resolve());

    expect(signal?.aborted).toBe(true);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("SECRET-ABORT")).not.toBeInTheDocument();
  });

  it("参数切换后旧请求即使晚到也不能覆盖新 Run", async () => {
    let resolveFirst!: (trace: RunRecordResponse) => void;
    let resolveSecond!: (trace: RunRecordResponse) => void;
    loadTrace
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveFirst = resolve;
      }))
      .mockReturnValueOnce(new Promise((resolve) => {
        resolveSecond = resolve;
      }));
    const view = renderTraceRoute();

    await act(async () => {
      await view.router.navigate(`/runs/${SECOND_RUN_ID}`);
    });
    await act(async () => {
      resolveSecond(sampleTrace({ run_id: SECOND_RUN_ID, model_name: "new-model" }));
    });
    expect(await screen.findByText("new-model")).toBeInTheDocument();

    await act(async () => {
      resolveFirst(sampleTrace({ model_name: "stale-model" }));
    });
    expect(screen.queryByText("stale-model")).not.toBeInTheDocument();
    expect(loadTrace).toHaveBeenCalledTimes(2);
  });

  it("缺失或非法 UUID 路由参数进入安全错误态且不发请求", async () => {
    renderTraceRoute("not-a-uuid");

    expect(await screen.findByRole("alert")).toHaveTextContent("运行标识无效，无法加载链路");
    expect(loadTrace).not.toHaveBeenCalled();
  });

  it("阶段 Usage 与总计逐字段不一致时显示明确警告", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      usage: usage({
        requests: 4,
        tool_calls: 3,
        input_tokens: 250,
        output_tokens: 50,
        cache_read_tokens: 31,
        cache_write_tokens: 10,
        total_tokens: 300,
      }),
    }));

    renderTraceRoute();

    const warning = await screen.findByRole("alert", { name: "Usage 合计警告" });
    expect(warning).toHaveTextContent("阶段 Usage 合计与运行总计不一致");
    expect(warning).toHaveTextContent("工具调用");
    expect(warning).toHaveTextContent("缓存读取 Token");
  });

  it("仅有 intent 阶段且现有阶段合计与总计不一致时仍显示警告", async () => {
    const intentUsage = usage({
      requests: 2,
      tool_calls: 1,
      input_tokens: 100,
      output_tokens: 20,
      cache_read_tokens: 10,
      cache_write_tokens: 5,
      total_tokens: 120,
    });
    loadTrace.mockResolvedValue(sampleTrace({
      intent_stage: {
        name: "intent",
        status: "completed",
        duration_ms: 520,
        usage: intentUsage,
      },
      extraction_stage: null,
      usage: { ...intentUsage, tool_calls: 2 },
    }));

    renderTraceRoute();

    const warning = await screen.findByRole("alert", { name: "Usage 合计警告" });
    expect(warning).toHaveTextContent("工具调用");
  });

  it("仅有 intent 阶段且其 Usage 等于总计时不显示警告", async () => {
    const intentUsage = usage({
      requests: 2,
      tool_calls: 1,
      input_tokens: 100,
      output_tokens: 20,
      cache_read_tokens: 10,
      cache_write_tokens: 5,
      total_tokens: 120,
    });
    loadTrace.mockResolvedValue(sampleTrace({
      intent_stage: {
        name: "intent",
        status: "completed",
        duration_ms: 520,
        usage: intentUsage,
      },
      extraction_stage: null,
      usage: intentUsage,
    }));

    renderTraceRoute();

    expect(await screen.findByRole("heading", { name: "Usage 明细" })).toBeInTheDocument();
    expect(screen.queryByRole("alert", { name: "Usage 合计警告" })).not.toBeInTheDocument();
  });

  it("两个阶段都缺失但运行总 Usage 非零时显示警告", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      intent_stage: null,
      extraction_stage: null,
      usage: usage({ requests: 1, total_tokens: 8 }),
    }));

    renderTraceRoute();

    const warning = await screen.findByRole("alert", { name: "Usage 合计警告" });
    expect(warning).toHaveTextContent("请求数");
    expect(warning).toHaveTextContent("总 Token");
  });

  it("运行中阶段 Usage 已产生但总计尚未更新时不显示终态对账警告", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      status: "running",
      intent_stage: {
        name: "intent",
        status: "running",
        duration_ms: null,
        usage: usage({ requests: 1, input_tokens: 40, total_tokens: 40 }),
      },
      extraction_stage: null,
      usage: usage(),
    }));

    renderTraceRoute();

    expect(await screen.findByRole("heading", { name: "Usage 明细" })).toBeInTheDocument();
    expect(screen.queryByRole("alert", { name: "Usage 合计警告" })).not.toBeInTheDocument();
  });

  it("失败记录只展示后端公开错误字段，不展示事件原文", async () => {
    loadTrace.mockResolvedValue(sampleTrace({
      status: "failed",
      error: {
        code: "extraction_run_failed",
        message: "结构化结果生成失败",
        stage: "extraction",
      },
    }));

    renderTraceRoute();

    const region = await screen.findByRole("region", { name: "运行错误" });
    expect(within(region).getByText("extraction_run_failed")).toBeInTheDocument();
    expect(region).toHaveTextContent("结构化结果生成失败");
    expect(region).toHaveTextContent("extraction");
    expect(screen.queryByText("SECRET-RAW-CHAIN-MESSAGE")).not.toBeInTheDocument();
  });
});
