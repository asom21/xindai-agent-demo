import { describe, expect, it } from "vitest";

import type {
  DirectAnswerResult,
  FetchResult,
  ResultFormat,
  RunEvent,
  UsageSnapshot,
} from "../types";
import { normalizeRunEventEnvelope } from "./fetchAgentApi";
import {
  consumeRunEvent,
  initialRunState,
  parseSseFrames,
  StreamProtocolError,
} from "./streamProtocol";

const RUN_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_RUN_ID = "33333333-3333-4333-8333-333333333333";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";
let eventSequence = 0;

const eventId = (): string => {
  eventSequence += 1;
  return `00000000-0000-4000-8000-${eventSequence.toString(16).padStart(12, "0")}`;
};

const emptyUsage = (): UsageSnapshot => ({
  requests: 0,
  tool_calls: 0,
  input_tokens: 0,
  output_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  total_tokens: 0,
});

const runEvent = (
  eventType: RunEvent["event_type"],
  overrides: Partial<RunEvent> = {},
): RunEvent => ({
  event_id: eventId(),
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:00Z",
  event_type: eventType,
  stage: "run",
  status: "running",
  message: eventType,
  ...overrides,
});

const directAnswer = (): DirectAnswerResult => ({
  result_type: "direct_answer",
  reason: "chat",
  answer: "你好，我可以识别材料并执行取数。",
  detected_document_type: null,
});

const genericJsonResult = (): Record<string, unknown> => ({
  status: "success",
  data: {
    arbitrary_field: "future-skill",
    nested: [{ value: 100 }, { value: null }],
  },
});

const completedEvent = (
  result: FetchResult,
  resultFormat: ResultFormat,
): RunEvent =>
  runEvent("run.completed", {
    stage: "run",
    status: "completed",
    usage_delta: { ...emptyUsage(), requests: 2, total_tokens: 30 },
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-v4-flash",
      requested_thinking: "low",
      effective_thinking: "low",
      model_request_count: 2,
      run_count: 2,
      duration_ms: 125,
      result_format: resultFormat,
      result,
    },
  });

const normalize = (event: RunEvent): RunEvent | null =>
  normalizeRunEventEnvelope({
    id: event.event_id,
    type: event.event_type,
    data: event,
  });

describe("parseSseFrames", () => {
  it("parses partial chunks, CRLF, multiline data, and preserves trailing input", () => {
    const first = parseSseFrames(
      "id: one\r\nevent: output.delta\r\ndata: {\"delta\":\"你",
    );
    expect(first.events).toEqual([]);

    const second = parseSseFrames(`${first.buffer}好"}\r\n\r\nid: trailing`);
    expect(second.events).toEqual([
      { id: "one", type: "output.delta", data: { delta: "你好" } },
    ]);
    expect(second.buffer).toBe("id: trailing");
  });

  it("ignores heartbeat comments and incomplete frames", () => {
    const parsed = parseSseFrames(
      ': keep-alive\n\nid: 1\nevent: stage.started\ndata: {"message":"开始"}\n\n',
    );
    expect(parsed.events).toEqual([
      { id: "1", type: "stage.started", data: { message: "开始" } },
    ]);
    expect(parseSseFrames("event: stage.started\ndata: {}\n\n").events).toEqual([]);
  });

  it("throws a safe protocol error for invalid JSON", () => {
    expect(() =>
      parseSseFrames("id: 1\nevent: run.started\ndata: {secret}\n\n"),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_sse_data",
      }),
    );
  });
});

describe("normalizeRunEventEnvelope", () => {
  it("accepts the generic public event contracts", () => {
    const events: RunEvent[] = [
      runEvent("run.started", {
        data: {
          trace_available: true,
          conversation_id: CONVERSATION_ID,
          model: "deepseek-v4-flash",
          requested_thinking: "low",
        },
      }),
      runEvent("stage.started", { stage: "intent" }),
      runEvent("intent.completed", {
        stage: "intent",
        status: "completed",
        data: {
          intent: {
            document_type: "Balance_Sheet",
            tags: [],
            confidence: 0.98,
            reason_summary: "识别为资产负债表",
          },
        },
      }),
      runEvent("direct_answer.completed", {
        stage: "router",
        status: "completed",
      }),
      runEvent("skill.selected", {
        stage: "router",
        status: "completed",
        data: { skill_id: "balance-sheet-extraction" },
      }),
      runEvent("capability.loaded", {
        stage: "extraction",
        status: "completed",
        data: { capability_id: "balance-sheet-extraction" },
      }),
      runEvent("model.request.completed", {
        stage: "extraction",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1, total_tokens: 10 },
        data: { model_request_count: 1 },
      }),
      runEvent("stage.completed", {
        stage: "extraction",
        status: "completed",
      }),
      runEvent("output.snapshot", {
        stage: "extraction",
        data: {
          result_format: "json",
          partial: true,
          result: { status: "success" },
        },
      }),
      runEvent("output.delta", {
        stage: "extraction",
        data: {
          result_format: "markdown",
          partial: true,
          delta: "## 结果",
        },
      }),
      completedEvent(genericJsonResult(), "json"),
      runEvent("run.failed", {
        stage: "run",
        status: "failed",
        usage_delta: { ...emptyUsage(), requests: 1, total_tokens: 10 },
        error: { code: "extraction_run_failed", message: "提取失败", stage: "extraction" },
        data: {
          trace_available: true,
          model_request_count: 1,
          run_count: 2,
          duration_ms: 50,
        },
      }),
    ];

    for (const event of events) {
      expect(normalize(event)).toEqual(event);
    }
  });

  it.each([
    ["json", genericJsonResult(), "json"],
    ["markdown", "## 流水提取结果", "markdown"],
    ["text", "其他材料处理结果", "text"],
    ["direct answer", directAnswer(), "text"],
  ] as const)("accepts a completed %s result", (_name, result, format) => {
    const event = completedEvent(result, format);
    expect(normalize(event)).toEqual(event);
  });

  it("accepts arbitrary JSON fields without financial business validation", () => {
    const result = {
      any_skill_can_define_this: true,
      row_no: "not-a-financial-row",
      confidence: "not-a-number",
      payload: [{ unknown: { deeply: "nested" } }],
    };
    const event = completedEvent(result, "json");
    expect(normalize(event)).toEqual(event);
  });

  it.each([
    [
      "snapshot with text format",
      runEvent("output.snapshot", {
        stage: "extraction",
        data: { result_format: "text", partial: true, result: {} },
      }),
    ],
    [
      "snapshot with string result",
      runEvent("output.snapshot", {
        stage: "extraction",
        data: { result_format: "json", partial: true, result: "{}" },
      }),
    ],
    [
      "delta with json format",
      runEvent("output.delta", {
        stage: "extraction",
        data: { result_format: "json", partial: true, delta: "{}" },
      }),
    ],
    [
      "delta with empty text",
      runEvent("output.delta", {
        stage: "extraction",
        data: { result_format: "text", partial: true, delta: "" },
      }),
    ],
    ["completed text declared as json", completedEvent("plain text", "json")],
    ["completed json declared as text", completedEvent({ ok: true }, "text")],
  ])("rejects an invalid generic output contract: %s", (_name, event) => {
    expect(() => normalize(event as RunEvent)).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
      }),
    );
  });

  it("does not expose removed validation events", () => {
    const event = {
      ...runEvent("stage.completed", { stage: "extraction", status: "completed" }),
      event_type: "validation.completed",
      stage: "validation",
    };
    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toBeNull();
  });

  it("ignores a structurally valid unknown event for forward compatibility", () => {
    const event = {
      ...runEvent("stage.started", { stage: "intent" }),
      event_type: "future.event",
    };
    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toBeNull();
  });

  it.each([
    ["frame id mismatch", (event: RunEvent) => ({ ...event, event_id: eventId() })],
    ["invalid run id", (event: RunEvent) => ({ ...event, run_id: "bad" })],
    ["invalid timestamp", (event: RunEvent) => ({ ...event, timestamp: "yesterday" })],
    ["invalid message", (event: RunEvent) => ({ ...event, message: "" })],
  ])("rejects malformed envelopes: %s", (_name, mutate) => {
    const event = runEvent("stage.started", { stage: "intent" });
    const data = mutate(event) as RunEvent;
    expect(() =>
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data,
      }),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
      }),
    );
  });
});

describe("consumeRunEvent", () => {
  it("replaces cumulative JSON snapshots and excludes them from the process timeline", () => {
    const first = runEvent("output.snapshot", {
      stage: "extraction",
      data: { result_format: "json", partial: true, result: { status: "running" } },
    });
    const second = runEvent("output.snapshot", {
      stage: "extraction",
      data: {
        result_format: "json",
        partial: true,
        result: { status: "success", data: { value: 1 } },
      },
    });

    const state = [first, second].reduce(consumeRunEvent, initialRunState());
    expect(state.result).toEqual(second.data?.result);
    expect(state.resultFormat).toBe("json");
    expect(state.resultPartial).toBe(true);
    expect(state.process).toEqual([]);
  });

  it("appends text and markdown deltas in order", () => {
    const events = [
      runEvent("output.delta", {
        stage: "extraction",
        data: { result_format: "markdown", partial: true, delta: "## 结果\n" },
      }),
      runEvent("output.delta", {
        stage: "extraction",
        data: { result_format: "markdown", partial: true, delta: "中文内容" },
      }),
    ];
    const state = events.reduce(consumeRunEvent, initialRunState());
    expect(state.result).toBe("## 结果\n中文内容");
    expect(state.resultFormat).toBe("markdown");
    expect(state.resultPartial).toBe(true);
  });

  it("uses run.completed as the authoritative result and metric snapshot", () => {
    const progressed = consumeRunEvent(
      initialRunState(),
      runEvent("output.snapshot", {
        stage: "extraction",
        data: { result_format: "json", partial: true, result: { incomplete: true } },
      }),
    );
    progressed.metrics.usage = { ...emptyUsage(), requests: 9, total_tokens: 999 };

    const terminal = completedEvent(genericJsonResult(), "json");
    const state = consumeRunEvent(progressed, terminal);

    expect(state.status).toBe("success");
    expect(state.result).toEqual(terminal.data?.result);
    expect(state.resultPartial).toBe(false);
    expect(state.previewIncomplete).toBe(false);
    expect(state.metrics).toEqual({
      runId: RUN_ID,
      durationMs: 125,
      modelRequestCount: 2,
      runCount: 2,
      usage: terminal.usage_delta,
    });
  });

  it("preserves streamed content as an incomplete preview after failure", () => {
    const preview = consumeRunEvent(
      initialRunState(),
      runEvent("output.delta", {
        stage: "extraction",
        data: { result_format: "text", partial: true, delta: "尚未完成" },
      }),
    );
    const failed = runEvent("run.failed", {
      stage: "run",
      status: "failed",
      usage_delta: { ...emptyUsage(), requests: 2, total_tokens: 30 },
      error: { code: "extraction_run_failed", message: "提取失败", stage: "extraction" },
      data: {
        trace_available: true,
        model_request_count: 2,
        run_count: 2,
        duration_ms: 50,
      },
    });

    const state = consumeRunEvent(preview, failed);
    expect(state.status).toBe("failed");
    expect(state.result).toBe("尚未完成");
    expect(state.previewIncomplete).toBe(true);
    expect(state.metrics.usage).toEqual(failed.usage_delta);
  });

  it("deduplicates events, binds the first run, and freezes terminal state", () => {
    const started = runEvent("run.started", {
      data: {
        trace_available: true,
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "high",
      },
    });
    const once = consumeRunEvent(initialRunState(), started);
    expect(consumeRunEvent(once, started)).toEqual(once);

    const foreign = { ...runEvent("stage.started", { stage: "intent" }), run_id: OTHER_RUN_ID };
    expect(consumeRunEvent(once, foreign)).toEqual(once);

    const completed = consumeRunEvent(once, completedEvent("完成", "text"));
    const laterFailure = runEvent("run.failed", {
      status: "failed",
      usage_delta: emptyUsage(),
      error: { code: "late_failure", message: "迟到失败" },
      data: {
        trace_available: true,
        model_request_count: 0,
        run_count: 0,
        duration_ms: 1,
      },
    });
    expect(consumeRunEvent(completed, laterFailure)).toEqual(completed);
  });
});
