import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { openFetchRun } from "../services/fetchAgentApi";
import type { FetchBusinessResult, RunEvent, UsageSnapshot } from "../types";
import { useFetchRun } from "./useFetchRun";

vi.mock("../services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../services/fetchAgentApi")>()),
  openFetchRun: vi.fn(),
}));

const run = vi.mocked(openFetchRun);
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

const otherResult = (summary = "本轮业务结果"): FetchBusinessResult => ({
  result_kind: "other_material",
  status: "success",
  document_type: "other",
  tags: ["经营与产品信息"],
  summary,
  sections: [],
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
  result: FetchBusinessResult = otherResult(),
  runId = RUN_ID,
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
      model_request_count: 3,
      run_count: 2,
      duration_ms: 1530,
      result,
    },
  });

const abortError = (): DOMException => new DOMException("aborted", "AbortError");

afterEach(() => {
  vi.clearAllMocks();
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
        documentText: "[]",
        thinkingLevel: "high",
      });
    });

    expect(accepted).toBe(true);
    expect(result.current.status).toBe("success");
    expect(result.current.result).toEqual(otherResult());
  });

  it("submits the current message, freshly parsed JSON, and thinking level", async () => {
    run.mockImplementation(async (_request, onEvent) => {
      onEvent(started());
      onEvent(completed());
    });
    const { result } = renderHook(() => useFetchRun());

    await act(async () => {
      await result.current.start({
        message: "提取这份材料",
        documentText: '{"company":"星河科技"}',
        thinkingLevel: "high",
      });
    });

    expect(run).toHaveBeenCalledTimes(1);
    expect(run.mock.calls[0]?.[0]).toEqual({
      message: "提取这份材料",
      document_payload: { company: "星河科技" },
      thinking_level: "high",
    });
    expect(run.mock.calls[0]?.[1]).toEqual(expect.any(Function));
    expect(run.mock.calls[0]?.[2]).toBeInstanceOf(AbortSignal);
    expect(result.current.messages).toEqual([
      expect.objectContaining({ role: "user", content: "提取这份材料" }),
      expect.objectContaining({ role: "assistant", result: otherResult() }),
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
        documentText: "[]",
        thinkingLevel: "medium",
      });
    });
    expect(result.current.result).toEqual(otherResult());

    act(() => {
      void result.current.start({
        message: "第二轮",
        documentText: '[{"page":2}]',
        thinkingLevel: "low",
      });
    });

    await waitFor(() => expect(run).toHaveBeenCalledTimes(2));
    expect(run.mock.calls[1]?.[0]).toEqual({
      conversation_id: CONVERSATION_ID,
      message: "第二轮",
      document_payload: [{ page: 2 }],
      thinking_level: "low",
    });
    expect(result.current.messages.map((message) => message.content)).toEqual([
      "第一轮",
      "取数完成",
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
      expect.arrayContaining([expect.objectContaining({ result: otherResult("旧回调污染") })]),
    );

    act(() => {
      secondCallback?.(started(SECOND_RUN_ID));
      secondCallback?.(completed(otherResult("第二轮结果"), SECOND_RUN_ID));
      resolveSecond?.();
    });
    await waitFor(() => expect(result.current.result).toEqual(otherResult("第二轮结果")));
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
        documentText: "[]",
        thinkingLevel: "high",
      });
    });
    expect(result.current.conversationId).toBe(CONVERSATION_ID);

    await act(async () => {
      await result.current.start({
        message: "第二轮",
        documentText: "[]",
        thinkingLevel: "low",
      });
    });

    expect(run.mock.calls[1]?.[0]).toEqual({
      conversation_id: CONVERSATION_ID,
      message: "第二轮",
      document_payload: [],
      thinking_level: "low",
    });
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
    act(() => {
      void result.current.start({ message: "第一轮", documentText: "[]", thinkingLevel: "off" });
    });
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    await act(async () => {
      secondAccepted = await result.current.start({
        message: "并发第二轮",
        documentText: "[]",
        thinkingLevel: "off",
      });
    });

    expect(secondAccepted).toBe(false);
    expect(run).toHaveBeenCalledTimes(1);
    act(() => resolveRun?.());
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
        documentText: "[]",
        thinkingLevel: "medium",
      });
    });
    await waitFor(() => expect(result.current.status).toBe("success"));

    let secondAccepted: boolean | undefined;
    await act(async () => {
      secondAccepted = await result.current.start({
        message: "清理期间不应接受",
        documentText: "[]",
        thinkingLevel: "medium",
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
        documentText: "[]",
        thinkingLevel: "medium",
      });
    });
    expect(thirdAccepted).toBe(true);
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("cancels without retry and exposes an explicit cancellation message", async () => {
    let signal: AbortSignal | undefined;
    run.mockImplementation(
      (_request, onEvent, currentSignal) =>
        new Promise<void>((_resolve, reject) => {
          signal = currentSignal;
          onEvent(started());
          currentSignal?.addEventListener("abort", () => reject(abortError()), { once: true });
        }),
    );
    const { result } = renderHook(() => useFetchRun());

    act(() => {
      void result.current.start({ message: "需要取消", documentText: "[]", thinkingLevel: "medium" });
    });
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    act(() => result.current.cancel());

    expect(signal?.aborted).toBe(true);
    expect(result.current.status).toBe("cancelled");
    expect(result.current.traceRunId).toBe(RUN_ID);
    expect(result.current.error?.message).toBe("本次运行已取消");
    expect(run).toHaveBeenCalledTimes(1);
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
      void result.current.start({ message: "卸载测试", documentText: "[]", thinkingLevel: "medium" });
    });
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    unmount();

    expect(signal?.aborted).toBe(true);
    expect(() => callback?.(completed())).not.toThrow();
    expect(run).toHaveBeenCalledTimes(1);
  });
});
