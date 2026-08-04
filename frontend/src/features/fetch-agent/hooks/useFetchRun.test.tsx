import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../../api/http";
import {
  fetchRunTrace,
  normalizeRunEventEnvelope,
  openFetchRun,
} from "../services/fetchAgentApi";
import type {
  FetchBusinessResult,
  FetchResult,
  ResultFormat,
  RunEvent,
  RunRecordResponse,
  UsageSnapshot,
} from "../types";
import { useFetchRun } from "./useFetchRun";

vi.mock("../services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../services/fetchAgentApi")>()),
  fetchRunTrace: vi.fn(),
  openFetchRun: vi.fn(),
}));

const run = vi.mocked(openFetchRun);
const trace = vi.mocked(fetchRunTrace);
const RUN_ID = "11111111-1111-4111-8111-111111111111";
const SECOND_RUN_ID = "33333333-3333-4333-8333-333333333333";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";
const FOREIGN_CONVERSATION_ID = "44444444-4444-4444-8444-444444444444";

const usage = (overrides: Partial<UsageSnapshot> = {}): UsageSnapshot => ({
  requests: 2,
  tool_calls: 1,
  input_tokens: 120,
  output_tokens: 30,
  cache_read_tokens: 10,
  cache_write_tokens: 4,
  total_tokens: 150,
  ...overrides,
});
const otherResult = (summary = "本轮业务结果"): FetchBusinessResult => summary;

const financialResult = (): string => JSON.stringify({
  status: "success",
  data: {
    arbitrary_field: "future-skill",
    nested: [{ value: 100 }],
  },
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
  message: "安全的公共事件",
  ...overrides,
});

const started = (runId = RUN_ID): RunEvent =>
  event("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "run.started", {
    run_id: runId,
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-v4-flash",
      requested_thinking: "high",
      effective_thinking: "high",
    },
  });

const completed = (
  result: FetchResult = otherResult(),
  runId = RUN_ID,
  resultFormat: ResultFormat = "text",
): RunEvent =>
  event("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "run.completed", {
    run_id: runId,
    status: "completed",
    usage_delta: usage(),
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-v4-flash",
      requested_thinking: "high",
      effective_thinking: "high",
      model_request_count: 2,
      run_count: 2,
      duration_ms: 1530,
      result_format: resultFormat,
      result,
    },
  });

const completedWithWarning = (): RunEvent => {
  const terminal = completed("截断但仍成功的原始结果");
  (terminal.data as unknown as Record<string, unknown>).warnings = [{
    code: "model_output_truncated",
    message: "模型输出达到长度上限，结果可能不完整",
    stage: "extraction",
  }];
  return terminal;
};

const abortError = (): DOMException => new DOMException("aborted", "AbortError");

const runRecord = (
  status: RunRecordResponse["status"],
  events: RunEvent[],
): RunRecordResponse => ({
  run_id: RUN_ID,
  conversation_id: CONVERSATION_ID,
  status,
  started_at: "2026-08-01T08:00:00Z",
  duration_ms: status === "running" ? null : 1_530,
  requested_thinking: "high",
  effective_thinking: "high",
  model_name: "deepseek-v4-flash",
  intent: null,
  decision: null,
  selected_skill_id: null,
  intent_stage: null,
  extraction_stage: null,
  events,
  usage: status === "running" ? usage({ requests: 1 }) : usage(),
  trace_id: null,
  span_id: null,
  logfire_url: null,
  error: null,
});

const streaming = {
  heartbeat_interval_ms: 50,
  stale_after_ms: 200,
};

afterEach(() => {
  vi.useRealTimers();
  vi.resetAllMocks();
});

describe("useFetchRun", () => {
  it("processes a valid terminal flow when mounted through React StrictMode", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(completed());
    });
    const { result } = renderHook(() => useFetchRun(), {
      reactStrictMode: true,
    });

    let accepted: boolean | undefined;
    await act(async () => {
      accepted = await result.current.start({
        message: "StrictMode 运行",
        thinkingLevel: "high",
      });
    });

    expect(accepted).toBe(true);
    expect(result.current.status).toBe("success");
    expect(result.current.result).toBeUndefined();
    expect(result.current.messages.at(-1)).toEqual(
      expect.objectContaining({ role: "assistant", content: otherResult(), format: "text" }),
    );
  });

  it.each([
    ["plain text", "资产总额为 100 万元"],
    ["Markdown", "# 财务材料\n\n- 资产：100"],
    ["JSON-looking text", '{"company":"星河科技"}'],
  ])("submits %s as the only visible message", async (_name, message) => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(completed());
    });
    const { result } = renderHook(() => useFetchRun(streaming));

    await act(async () => {
      await result.current.start({
        message,
        thinkingLevel: "high",
      });
    });

    expect(run).toHaveBeenCalledTimes(1);
    expect(run.mock.calls[0]?.[0]).toEqual({
      message,
      thinking_level: "high",
    });
    expect(run.mock.calls[0]?.[1]).toEqual(expect.any(Function));
    expect(run.mock.calls[0]?.[2]).toBeInstanceOf(AbortSignal);
    expect(result.current.messages).toEqual([
      expect.objectContaining({ role: "user", content: message }),
      expect.objectContaining({ role: "assistant", content: otherResult(), format: "text" }),
    ]);
  });

  it("keeps chat history, clears per-run feedback, reuses conversation id, and ignores an old callback", async () => {
    let firstCallback: ((current: RunEvent) => void) | undefined;
    let secondCallback: ((current: RunEvent) => void) | undefined;
    let resolveSecond: (() => void) | undefined;
    run
      .mockImplementationOnce(async (_request, onEvent) => {
        firstCallback = onEvent;
        onEvent(started());
        onEvent(
          event("cccccccc-cccc-4ccc-8ccc-cccccccccccc", "stage.started", {
            stage: "intent",
          }),
        );
        onEvent(completed());
      })
      .mockImplementationOnce(
        (_request, onEvent, signal) =>
          new Promise<void>((resolve, reject) => {
            secondCallback = onEvent;
            resolveSecond = resolve;
            signal?.addEventListener("abort", () => reject(abortError()), { once: true });
          }),
      );
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "第一轮",
        thinkingLevel: "low",
      });
    });
    expect(result.current.result).toBeUndefined();

    act(() => {
      void result.current.start({
        message: "第二轮",
        thinkingLevel: "low",
      });
    });

    await waitFor(() => expect(run).toHaveBeenCalledTimes(2));
    expect(run.mock.calls[1]?.[0]).toEqual({
      conversation_id: CONVERSATION_ID,
      message: "第二轮",
      thinking_level: "low",
    });
    expect(result.current.messages.map((message) => message.content)).toEqual([
      "第一轮",
      "本轮业务结果",
      "第二轮",
    ]);
    expect(result.current.process).toEqual([]);
    expect(result.current.result).toBeUndefined();
    expect(result.current.metrics).toEqual({});
    expect(result.current.error).toBeUndefined();

    act(() => {
      firstCallback?.(completed(otherResult("旧回调污染")));
    });
    expect(result.current.result).toBeUndefined();
    expect(result.current.messages).not.toEqual(
      expect.arrayContaining([expect.objectContaining({ content: otherResult("旧回调污染") })]),
    );

    act(() => {
      secondCallback?.(started(SECOND_RUN_ID));
      secondCallback?.(completed(otherResult("第二轮结果"), SECOND_RUN_ID));
      resolveSecond?.();
    });
    await waitFor(() => expect(result.current.messages.at(-1)?.content).toBe("第二轮结果"));
  });

  it("does not let a reducer-rejected foreign run pollute the next conversation id", async () => {
    run
      .mockImplementationOnce(async (_request, onEvent) => {
        onEvent(started());
        onEvent(
          event("dddddddd-dddd-4ddd-8ddd-dddddddddddd", "run.started", {
            run_id: SECOND_RUN_ID,
            data: {
              conversation_id: FOREIGN_CONVERSATION_ID,
              model: "deepseek-v4-flash",
              requested_thinking: "high",
              effective_thinking: "high",
            },
          }),
        );
        onEvent(
          event("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", "run.failed", {
            status: "failed",
            error: { code: "run_failed", message: "运行失败", stage: "run" },
          }),
        );
      })
      .mockResolvedValueOnce();
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "第一轮",
        thinkingLevel: "high",
      });
    });
    expect(result.current.conversationId).toBe(CONVERSATION_ID);

    await act(async () => {
      await result.current.start({
        message: "第二轮",
        thinkingLevel: "low",
      });
    });

    expect(run.mock.calls[1]?.[0]).toEqual({
      conversation_id: CONVERSATION_ID,
      message: "第二轮",
      thinking_level: "low",
    });
  });

  it("routes ordinary conversation through other and returns the Run2 text", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(event("99999999-9999-4999-8999-999999999998", "decision.completed", {
        stage: "intent",
        status: "completed",
        data: {
          decision: {
            decision: "route",
            intent: { document_type: "other", tag: "" },
          },
        },
      }));
      onEvent(completed("已识别但暂不支持 other。"));
    });
    const { result } = renderHook(() => useFetchRun());

    let accepted: boolean | undefined;
    await act(async () => {
      accepted = await result.current.start({
        message: "你好",
        thinkingLevel: "low",
      });
    });

    expect(accepted).toBe(true);
    expect(run.mock.calls[0]?.[0]).toMatchObject({
      message: "你好",
      thinking_level: "low",
    });
    expect(result.current.messages).toEqual([
      expect.objectContaining({ role: "user", content: "你好" }),
      expect.objectContaining({ role: "assistant", content: "已识别但暂不支持 other。", format: "text" }),
    ]);
    expect(result.current.result).toBeUndefined();
  });

  it("uses only the terminal Run2 text and appends it once", async () => {
    const terminal = completed("可信终态结果");
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(event("99999999-9999-4999-8999-999999999999", "decision.completed", {
        stage: "intent",
        status: "completed",
        message: "不可作为结果正文的过程消息",
        data: {
          decision: {
            decision: "route",
            intent: { document_type: "other", tag: "" },
          },
        },
      }));
      onEvent(terminal);
      onEvent(terminal);
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "闲聊",
        thinkingLevel: "low",
      });
    });

    expect(result.current.messages.map((message) => message.content)).toEqual([
      "闲聊",
      "可信终态结果",
    ]);
    expect(result.current.messages).not.toEqual(
      expect.arrayContaining([
        expect.objectContaining({ content: "不可作为结果正文的过程消息" }),
      ]),
    );
    expect(result.current.result).toBeUndefined();
  });

  it("serializes a financial JSON result into one formatted Agent message", async () => {
    const payload = financialResult();
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(completed(payload, RUN_ID, "text"));
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({ message: "提取资产负债表", thinkingLevel: "low" });
    });

    expect(result.current.messages.at(-1)).toEqual(
      expect.objectContaining({
        role: "assistant",
        format: "text",
        content: payload,
      }),
    );
    expect(result.current.result).toBeUndefined();
    expect(result.current.resultFormat).toBeUndefined();
  });

  it("attaches terminal warnings to the final Agent message", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(completedWithWarning());
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({ message: "提取长材料", thinkingLevel: "low" });
    });

    expect(result.current.messages.at(-1)).toEqual(
      expect.objectContaining({
        role: "assistant",
        content: "截断但仍成功的原始结果",
        warnings: [expect.objectContaining({ code: "model_output_truncated" })],
      }),
    );
  });

  it("shows a normalized plain text terminal result", async () => {
    const terminal = completed("后端普通文本结果");
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      const normalized = normalizeRunEventEnvelope({
        id: terminal.event_id,
        type: terminal.event_type,
        data: terminal,
      });
      if (normalized) {
        onEvent(normalized);
      }
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({ message: "打招呼", thinkingLevel: "low" });
    });

    expect(result.current.messages.map((message) => message.content)).toEqual([
      "打招呼",
      "后端普通文本结果",
    ]);
    expect(result.current.result).toBeUndefined();
  });

  it("preserves a safe backend 422 error before any SSE event without synthetic metrics", async () => {
    run.mockRejectedValue(
      new ApiError("invalid_run_request", "运行请求无效", 422, "run"),
    );
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "过长消息",
        thinkingLevel: "low",
      });
    });

    expect(result.current.status).toBe("failed");
    expect(result.current.error).toEqual({
      code: "invalid_run_request",
      message: "运行请求无效",
      stage: "run",
    });
    expect(result.current.hasEvents).toBe(false);
    expect(result.current.process).toEqual([]);
    expect(result.current.metrics).toEqual({});
    expect(result.current.traceRunId).toBeUndefined();
    expect(result.current.messages).toEqual([
      expect.objectContaining({ role: "user", content: "过长消息" }),
    ]);
  });

  it("preserves real streamed progress when a later transport failure occurs", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      throw new ApiError("temporarily_unavailable", "服务暂时不可用", 503, "run");
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "提取",
        thinkingLevel: "high",
      });
    });

    expect(result.current.hasEvents).toBe(true);
    expect(result.current.traceRunId).toBe(RUN_ID);
    expect(result.current.error).toEqual({
      code: "temporarily_unavailable",
      message: "服务暂时不可用",
      stage: "run",
    });
  });

  it("updates live elapsed time after the run starts and keeps the connection healthy on activity", async () => {
    vi.useFakeTimers();
    let signal: AbortSignal | undefined;
    run.mockImplementation(
      (_request, onEvent, currentSignal, options) =>
        new Promise<void>((_resolve, reject) => {
          signal = currentSignal;
          onEvent(started());
          options?.onActivity?.();
          currentSignal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    const { result } = renderHook(() => useFetchRun({
      ...streaming,
      stale_after_ms: 2_000,
    }));
    let activeRun: Promise<boolean> | undefined;

    act(() => {
      activeRun = result.current.start({
        message: "长运行",
        thinkingLevel: "low",
      });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });

    expect(result.current.status).toBe("running");
    expect(result.current.metrics.durationMs).toBeGreaterThanOrEqual(1_000);
    expect(result.current.connectionStatus).toBe("healthy");

    act(() => result.current.cancel());
    await act(async () => {
      await activeRun;
    });
    expect(signal?.aborted).toBe(true);
  });

  it("recovers a completed terminal snapshot after the stream is stale", async () => {
    vi.useFakeTimers();
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(started());
          signal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    trace.mockResolvedValue(runRecord("completed", [started(), completed()]));
    const { result } = renderHook(() => useFetchRun(streaming));
    let activeRun: Promise<boolean> | undefined;

    act(() => {
      activeRun = result.current.start({
        message: "等待终态",
        thinkingLevel: "high",
      });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms);
    });
    await act(async () => {
      await activeRun;
    });

    expect(trace).toHaveBeenCalledWith(RUN_ID, expect.any(AbortSignal));
    expect(result.current.status).toBe("success");
    expect(result.current.metrics.durationMs).toBe(1_530);
    expect(result.current.metrics.modelRequestCount).toBe(2);
    expect(result.current.messages.at(-1)).toEqual(
      expect.objectContaining({ content: otherResult(), format: "text" }),
    );
  });

  it("keeps terminal warnings when the successful result is recovered", async () => {
    vi.useFakeTimers();
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(started());
          signal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    trace.mockResolvedValue(runRecord("completed", [started(), completedWithWarning()]));
    const { result } = renderHook(() => useFetchRun(streaming));
    let activeRun: Promise<boolean> | undefined;

    act(() => {
      activeRun = result.current.start({ message: "恢复截断结果", thinkingLevel: "low" });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms);
      await activeRun;
    });

    expect(result.current.messages.at(-1)).toEqual(
      expect.objectContaining({
        warnings: [expect.objectContaining({ code: "model_output_truncated" })],
      }),
    );
  });

  it("polls a still-running record and then consumes its authoritative terminal event", async () => {
    vi.useFakeTimers();
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(started());
          signal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    trace
      .mockResolvedValueOnce(runRecord("running", [started()]))
      .mockResolvedValueOnce(runRecord("completed", [started(), completed()]));
    const { result } = renderHook(() => useFetchRun(streaming));
    let activeRun: Promise<boolean> | undefined;

    act(() => {
      activeRun = result.current.start({
        message: "轮询终态",
        thinkingLevel: "low",
      });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms);
    });
    expect(result.current.connectionStatus).toBe("checking");
    expect(trace).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.heartbeat_interval_ms);
      await activeRun;
    });

    expect(trace).toHaveBeenCalledTimes(2);
    expect(result.current.status).toBe("success");
  });

  it("preserves progress and reports stream_interrupted when no terminal record appears", async () => {
    vi.useFakeTimers();
    run.mockImplementation(
      (_request, onEvent, signal) =>
        new Promise<void>((_resolve, reject) => {
          onEvent(started());
          onEvent(event("cccccccc-cccc-4ccc-8ccc-cccccccccccc", "stage.started", {
            stage: "extraction",
          }));
          signal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    trace.mockResolvedValue(runRecord("running", [started()]));
    const { result } = renderHook(() => useFetchRun(streaming));
    let activeRun: Promise<boolean> | undefined;

    act(() => {
      activeRun = result.current.start({
        message: "断流",
        thinkingLevel: "low",
      });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms);
    });
    expect(result.current.connectionStatus).toBe("checking");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms);
      await activeRun;
    });

    expect(result.current.status).toBe("failed");
    expect(result.current.error).toEqual({
      code: "stream_interrupted",
      message: "运行连接已中断，暂时无法确认最终状态",
      stage: "run",
    });
    expect(result.current.process).toEqual([
      expect.objectContaining({ stage: "extraction" }),
    ]);
    expect(result.current.runId).toBe(RUN_ID);
    expect(result.current.traceRunId).toBe(RUN_ID);
  });

  it("recovers the terminal record when the stream ends normally without a terminal frame", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
    });
    trace.mockResolvedValue(runRecord("completed", [started(), completed()]));
    const { result } = renderHook(() => useFetchRun(streaming));

    let accepted: boolean | undefined;
    await act(async () => {
      accepted = await result.current.start({
        message: "EOF 恢复",
        thinkingLevel: "low",
      });
    });

    expect(accepted).toBe(true);
    expect(trace).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("success");
  });

  it("prevents concurrent starts", async () => {
    let resolveRun: (() => void) | undefined;
    run.mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          resolveRun = resolve;
        }),
    );
    const { result } = renderHook(() => useFetchRun());

    let secondAccepted: boolean | undefined;
    let firstRun: Promise<boolean> | undefined;
    act(() => {
      firstRun = result.current.start({
        message: "第一轮",
        thinkingLevel: "off",
      });
    });
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    await act(async () => {
      secondAccepted = await result.current.start({
        message: "并发第二轮",
        thinkingLevel: "off",
      });
    });

    expect(secondAccepted).toBe(false);
    expect(run).toHaveBeenCalledTimes(1);
    await act(async () => {
      resolveRun?.();
      await firstRun;
    });
  });

  it("holds the concurrency lock until the terminal stream promise actually settles", async () => {
    let settleFirst: (() => void) | undefined;
    run
      .mockImplementationOnce(
        (_request, onEvent) =>
          new Promise<void>((resolve) => {
            settleFirst = resolve;
            onEvent(started());
            onEvent(completed());
          }),
      )
      .mockImplementation(async (_request, onEvent) => {
        onEvent(started(SECOND_RUN_ID));
        onEvent(completed(otherResult("后续结果"), SECOND_RUN_ID));
      });
    const { result } = renderHook(() => useFetchRun());
    let firstRun: Promise<boolean> | undefined;

    act(() => {
      firstRun = result.current.start({
        message: "第一轮",
        thinkingLevel: "low",
      });
    });
    await waitFor(() => expect(result.current.status).toBe("success"));

    let secondAccepted: boolean | undefined;
    await act(async () => {
      secondAccepted = await result.current.start({
        message: "清理期间不应接受",
        thinkingLevel: "low",
      });
    });
    expect(secondAccepted).toBe(false);
    expect(run).toHaveBeenCalledTimes(1);

    await act(async () => {
      settleFirst?.();
      await firstRun;
    });

    let thirdAccepted: boolean | undefined;
    await act(async () => {
      thirdAccepted = await result.current.start({
        message: "清理结束后允许",
        thinkingLevel: "low",
      });
    });
    expect(thirdAccepted).toBe(true);
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("cancels without retry and exposes an explicit cancellation message", async () => {
    vi.useFakeTimers();
    let signal: AbortSignal | undefined;
    run.mockImplementation(
      (_request, onEvent, currentSignal) =>
        new Promise<void>((_resolve, reject) => {
          signal = currentSignal;
          onEvent(started());
          currentSignal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    const { result } = renderHook(() => useFetchRun(streaming));

    let activeRun: Promise<boolean> | undefined;
    act(() => {
      activeRun = result.current.start({
        message: "需要取消",
        thinkingLevel: "low",
      });
    });
    expect(run).toHaveBeenCalledTimes(1);
    act(() => result.current.cancel());
    await act(async () => {
      await activeRun;
    });

    expect(signal?.aborted).toBe(true);
    expect(result.current.status).toBe("cancelled");
    expect(result.current.traceRunId).toBe(RUN_ID);
    expect(result.current.error?.message).toBe("本次运行已取消");
    expect(run).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(streaming.stale_after_ms * 2);
    });
    expect(trace).not.toHaveBeenCalled();
  });

  it("aborts an active request on unmount and ignores late events", async () => {
    let callback: ((current: RunEvent) => void) | undefined;
    let signal: AbortSignal | undefined;
    run.mockImplementation(
      (_request, onEvent, currentSignal) =>
        new Promise<void>((_resolve, reject) => {
          callback = onEvent;
          signal = currentSignal;
          currentSignal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    const { result, unmount } = renderHook(() => useFetchRun());

    act(() => {
      void result.current.start({ message: "卸载测试", thinkingLevel: "low" });
    });
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    unmount();

    expect(signal?.aborted).toBe(true);
    expect(() => callback?.(completed())).not.toThrow();
    expect(run).toHaveBeenCalledTimes(1);
  });
});
