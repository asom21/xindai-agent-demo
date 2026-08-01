import { describe, expect, it } from "vitest";

import type { RunEvent, UsageSnapshot } from "../types";
import {
  consumeRunEvent,
  initialRunState,
  parseSseFrames,
  StreamProtocolError,
} from "./streamProtocol";
import { normalizeRunEventEnvelope } from "./fetchAgentApi";

const RUN_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";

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
  message: eventType,
  ...overrides,
});

describe("parseSseFrames", () => {
  it("parses partial and multiline SSE frames", () => {
    const first = parseSseFrames(
      'id: 1\nevent: stage.started\ndata: {"message":"正在',
    );

    expect(first.events).toEqual([]);

    const second = parseSseFrames(first.buffer + '执行"}\n\n');

    expect(second.events[0]).toEqual({
      id: "1",
      type: "stage.started",
      data: { message: "正在执行" },
    });
    expect(second.buffer).toBe("");
  });

  it("supports CRLF, arbitrary chunks, multiple frames, multiline data, and trailing data", () => {
    const chunks = [
      "id: 1\r",
      '\nevent: stage.started\r\ndata: {"message":\r\n',
      'data: "第一步"}\r\n\r\nid: 2\nevent: stage.completed\n',
      'data: {"message":"完成"}\n\nid: 3\nevent: run.completed\ndata: {"unfinished":',
    ];
    const events: ReturnType<typeof parseSseFrames>["events"] = [];
    let buffer = "";

    for (const chunk of chunks) {
      const parsed = parseSseFrames(buffer + chunk);
      events.push(...parsed.events);
      buffer = parsed.buffer;
    }

    expect(events).toEqual([
      {
        id: "1",
        type: "stage.started",
        data: { message: "第一步" },
      },
      {
        id: "2",
        type: "stage.completed",
        data: { message: "完成" },
      },
    ]);
    expect(buffer).toContain("id: 3");
  });

  it("only accepts terminated frames containing id, event, and data", () => {
    const parsed = parseSseFrames(
      'event: stage.started\ndata: {"message":"missing id"}\n\n' +
        'id: 2\ndata: {"message":"missing event"}\n\n' +
        "id: 3\nevent: stage.started\n\n",
    );

    expect(parsed.events).toEqual([]);
    expect(parsed.buffer).toBe("");
  });

  it("raises a safe protocol error for invalid JSON data", () => {
    expect(() =>
      parseSseFrames("id: 1\nevent: run.started\ndata: {secret}\n\n"),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_sse_data",
        message: "事件流数据不是有效的 JSON",
      }),
    );

    try {
      parseSseFrames("id: 1\nevent: run.started\ndata: {secret}\n\n");
    } catch (error) {
      expect(String(error)).not.toContain("secret");
    }
  });
});

describe("normalizeRunEventEnvelope", () => {
  it("normalizes a valid envelope to the single backend RunEvent shape", () => {
    const event = runEvent("event-1", "stage.started", {
      stage: "intent",
      message: "正在执行",
    });

    expect(
      normalizeRunEventEnvelope({
        id: "event-1",
        type: "stage.started",
        data: event,
      }),
    ).toEqual(event);
  });

  it.each([
    {
      name: "id mismatch",
      envelope: {
        id: "outer-id",
        type: "stage.started",
        data: runEvent("inner-id", "stage.started"),
      },
    },
    {
      name: "event mismatch",
      envelope: {
        id: "event-1",
        type: "stage.completed",
        data: runEvent("event-1", "stage.started"),
      },
    },
    {
      name: "malformed event",
      envelope: {
        id: "event-1",
        type: "stage.started",
        data: { event_id: "event-1", event_type: "stage.started" },
      },
    },
    {
      name: "malformed usage",
      envelope: {
        id: "event-usage",
        type: "model.request.completed",
        data: runEvent("event-usage", "model.request.completed", {
          usage_delta: { total_tokens: "secret" } as unknown as UsageSnapshot,
        }),
      },
    },
    {
      name: "malformed public event data",
      envelope: {
        id: "event-data",
        type: "model.request.completed",
        data: runEvent("event-data", "model.request.completed", {
          data: { model_request_count: "two" } as unknown as RunEvent["data"],
        }),
      },
    },
    {
      name: "platform metadata mixed into business result",
      envelope: {
        id: "event-result",
        type: "run.completed",
        data: runEvent("event-result", "run.completed", {
          status: "completed",
          data: {
            result: {
              result_kind: "other_material",
              status: "success",
              document_type: "other",
              tags: [],
              summary: "ok",
              sections: [],
              run_id: RUN_ID,
            } as unknown as NonNullable<RunEvent["data"]>["result"],
          },
        }),
      },
    },
    {
      name: "prototype-like business result kind",
      envelope: {
        id: "event-prototype",
        type: "run.completed",
        data: runEvent("event-prototype", "run.completed", {
          status: "completed",
          data: {
            result: {
              result_kind: "toString",
            } as unknown as NonNullable<RunEvent["data"]>["result"],
          },
        }),
      },
    },
    {
      name: "malformed intent",
      envelope: {
        id: "event-intent-malformed",
        type: "intent.completed",
        data: runEvent("event-intent-malformed", "intent.completed", {
          stage: "intent",
          status: "completed",
          data: { intent: {} as NonNullable<RunEvent["data"]>["intent"] },
        }),
      },
    },
    {
      name: "malformed financial statement period",
      envelope: {
        id: "event-period-malformed",
        type: "run.completed",
        data: runEvent("event-period-malformed", "run.completed", {
          status: "completed",
          data: {
            result: {
              result_kind: "financial_statement",
              status: "success",
              document_type: "Balance_Sheet",
              report_info: [],
              periods: [null],
              confidence_score: 90,
            } as unknown as NonNullable<RunEvent["data"]>["result"],
          },
        }),
      },
    },
    {
      name: "malformed validation checks",
      envelope: {
        id: "event-validation-malformed",
        type: "validation.completed",
        data: runEvent("event-validation-malformed", "validation.completed", {
          stage: "validation",
          status: "completed",
          data: {
            validation: {
              status: "passed",
              checks: [{}],
              missing_fields: [],
            } as unknown as NonNullable<RunEvent["data"]>["validation"],
          },
        }),
      },
    },
  ])("raises a safe client protocol error for $name", ({ envelope }) => {
    expect(() => normalizeRunEventEnvelope(envelope)).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
        message: "事件流中的运行事件不一致或不完整",
      }),
    );
  });

  it("ignores a structurally valid unknown event for forward compatibility", () => {
    const unknownEvent = {
      ...runEvent("event-new", "stage.started"),
      event_type: "backend.extended",
      stage: "future-stage",
      status: "queued",
      message: "new event",
    };

    expect(
      normalizeRunEventEnvelope({
        id: "event-new",
        type: "backend.extended",
        data: unknownEvent,
      }),
    ).toBeNull();
  });
});

describe("consumeRunEvent", () => {
  it("initializes run identity, model, and requested Thinking from run.started", () => {
    const started = runEvent("event-started", "run.started", {
      data: {
        conversation_id: CONVERSATION_ID,
        model: "deepseek-chat",
        requested_thinking: "high",
        effective_thinking: "high",
      },
    });

    const state = consumeRunEvent(initialRunState(), started);

    expect(state).toMatchObject({
      status: "running",
      runId: RUN_ID,
      conversationId: CONVERSATION_ID,
      model: "deepseek-chat",
      requestedThinking: "high",
      effectiveThinking: "high",
    });
    expect(state.events).toEqual([started]);
  });

  it("incrementally merges stage, capability, model, intent, skill, and validation progress", () => {
    const events: RunEvent[] = [
      runEvent("event-stage", "stage.started", {
        stage: "intent",
        message: "模型正在推理",
      }),
      runEvent("event-intent", "intent.completed", {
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
      runEvent("event-skill", "skill.selected", {
        stage: "router",
        status: "completed",
        data: { skill_id: "balance-sheet" },
      }),
      runEvent("event-capability", "capability.loaded", {
        stage: "extraction",
        status: "completed",
        data: { capability_id: "balance-sheet" },
      }),
      runEvent("event-model", "model.request.completed", {
        stage: "extraction",
        status: "completed",
        usage_delta: {
          ...emptyUsage(),
          requests: 1,
          input_tokens: 10,
          output_tokens: 5,
          total_tokens: 15,
        },
        data: { model_request_count: 1 },
      }),
      runEvent("event-validation", "validation.completed", {
        stage: "validation",
        status: "completed",
        data: {
          validation: {
            status: "passed",
            checks: [],
            missing_fields: [],
          },
        },
      }),
    ];

    const state = events.reduce(consumeRunEvent, initialRunState());

    expect(state.process).toHaveLength(events.length);
    expect(state.capabilities).toEqual(["balance-sheet"]);
    expect(state.selectedSkillId).toBe("balance-sheet");
    expect(state.intent?.document_type).toBe("Balance_Sheet");
    expect(state.validation?.status).toBe("passed");
    expect(state.metrics).toMatchObject({
      modelRequestCount: 1,
      usage: { total_tokens: 15 },
    });
  });

  it("keeps business result separate from completed run metrics", () => {
    const completed = runEvent("event-completed", "run.completed", {
      status: "completed",
      usage_delta: {
        ...emptyUsage(),
        requests: 2,
        input_tokens: 30,
        output_tokens: 10,
        total_tokens: 40,
      },
      data: {
        conversation_id: CONVERSATION_ID,
        model: "deepseek-chat",
        requested_thinking: "medium",
        effective_thinking: "medium",
        model_request_count: 2,
        run_count: 2,
        duration_ms: 125.5,
        result: {
          result_kind: "other_material",
          status: "success",
          document_type: "other",
          tags: ["经营与产品信息"],
          summary: "经营情况稳定",
          sections: [],
        },
      },
    });

    const state = consumeRunEvent(initialRunState(), completed);

    expect(state.status).toBe("success");
    expect(state.result).toEqual(completed.data?.result);
    expect(state.result).not.toHaveProperty("run_id");
    expect(state.metrics).toEqual({
      runId: RUN_ID,
      durationMs: 125.5,
      modelRequestCount: 2,
      runCount: 2,
      usage: completed.usage_delta,
    });
  });

  it("sets a failure error while preserving accumulated process", () => {
    const progressed = [
      runEvent("event-stage", "stage.started", { stage: "extraction" }),
      runEvent("event-model", "model.request.completed", {
        stage: "extraction",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1, total_tokens: 8 },
        data: { model_request_count: 1 },
      }),
    ].reduce(consumeRunEvent, initialRunState());
    const failed = runEvent("event-failed", "run.failed", {
      stage: "validation",
      status: "failed",
      error: {
        code: "validation_failed",
        message: "校验失败",
        stage: "validation",
      },
      usage_delta: { ...emptyUsage(), total_tokens: 8 },
      data: { duration_ms: 50 },
    });

    const state = consumeRunEvent(progressed, failed);

    expect(state.status).toBe("failed");
    expect(state.error).toEqual(failed.error);
    expect(state.process).toEqual(progressed.process);
    expect(state.events).toEqual([...progressed.events, failed]);
    expect(state.metrics).toMatchObject({
      runId: RUN_ID,
      durationMs: 50,
      modelRequestCount: 1,
      usage: { total_tokens: 8 },
    });
  });

  it("does not accumulate duplicate event ids and safely ignores unknown events", () => {
    const stage = runEvent("event-stage", "stage.started", { stage: "intent" });
    const once = consumeRunEvent(initialRunState(), stage);

    expect(consumeRunEvent(once, stage)).toBe(once);
    expect(
      consumeRunEvent(once, {
        ...stage,
        event_id: "event-unknown",
        event_type: "backend.extended",
      } as unknown as RunEvent),
    ).toBe(once);
  });
});
