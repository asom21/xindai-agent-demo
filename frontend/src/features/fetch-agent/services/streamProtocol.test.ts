import { describe, expect, it } from "vitest";

import type {
  AmountField,
  FinancialStatementResult,
  RunEvent,
  SourceField,
  StatementPeriod,
  UsageSnapshot,
  ValidationCheck,
} from "../types";
import {
  consumeRunEvent,
  initialRunState,
  parseSseFrames,
  StreamProtocolError,
} from "./streamProtocol";
import { normalizeRunEventEnvelope } from "./fetchAgentApi";

const RUN_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";
const GENERATED_EVENT_IDS = new Map<string, string>();

const eventIdFor = (seed: string): string => {
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(seed)) {
    return seed;
  }
  const existing = GENERATED_EVENT_IDS.get(seed);
  if (existing) {
    return existing;
  }
  const suffix = (GENERATED_EVENT_IDS.size + 1).toString(16).padStart(12, "0");
  const generated = `00000000-0000-4000-8000-${suffix}`;
  GENERATED_EVENT_IDS.set(seed, generated);
  return generated;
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
  eventId: string,
  eventType: RunEvent["event_type"],
  overrides: Partial<RunEvent> = {},
): RunEvent => ({
  event_id: eventIdFor(eventId),
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:00Z",
  event_type: eventType,
  stage: "run",
  status: "running",
  message: eventType,
  ...overrides,
});

const validOtherResult = () => ({
  result_kind: "other_material" as const,
  status: "success" as const,
  document_type: "other" as const,
  tags: [],
  summary: "材料摘要",
  sections: [],
});

const validAmountField = (): AmountField => ({
  field_id: "cash",
  label: "货币资金",
  row_no: "0001",
  section: "current_assets",
  calculation_role: "component",
  sign: 1,
  confidence: 90,
});

const validFinancialResult = (): FinancialStatementResult => ({
  result_kind: "financial_statement",
  status: "success",
  document_type: "Balance_Sheet",
  report_info: [{ name: "企业名称", confidence: 99 }],
  periods: [
    {
      report_year: "2025",
      fields: [validAmountField()],
    },
  ],
  confidence_score: 90,
});

const completedWithResult = (
  seed: string,
  result: FinancialStatementResult,
): RunEvent =>
  runEvent(seed, "run.completed", {
    stage: "run",
    status: "completed",
    usage_delta: emptyUsage(),
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-chat",
      requested_thinking: "medium",
      model_request_count: 2,
      run_count: 2,
      duration_ms: 10,
      result,
    },
  });

const validKnownEvents = (): RunEvent[] => [
  runEvent("contract-run-started", "run.started", {
    stage: "run",
    status: "running",
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-chat",
      requested_thinking: "medium",
    },
  }),
  runEvent("contract-stage-started", "stage.started", {
    stage: "validation",
    status: "running",
  }),
  runEvent("contract-intent", "intent.completed", {
    stage: "intent",
    status: "completed",
    data: {
      intent: {
        document_type: "Balance_Sheet",
        tags: [],
        confidence: 0.9,
        reason_summary: "资产负债表",
      },
    },
  }),
  runEvent("contract-skill", "skill.selected", {
    stage: "router",
    status: "completed",
    data: { skill_id: "balance-sheet" },
  }),
  runEvent("contract-capability", "capability.loaded", {
    stage: "extraction",
    status: "completed",
    data: { capability_id: "balance-sheet" },
  }),
  runEvent("contract-model", "model.request.completed", {
    stage: "extraction",
    status: "completed",
    usage_delta: { ...emptyUsage(), requests: 1 },
    data: { model_request_count: 1 },
  }),
  runEvent("contract-validation", "validation.completed", {
    stage: "validation",
    status: "completed",
    data: {
      validation: { status: "passed", checks: [], missing_fields: [] },
    },
  }),
  runEvent("contract-stage-completed", "stage.completed", {
    stage: "intent",
    status: "completed",
  }),
  runEvent("contract-run-completed", "run.completed", {
    stage: "run",
    status: "completed",
    usage_delta: { ...emptyUsage(), requests: 2 },
    data: {
      trace_available: true,
      conversation_id: CONVERSATION_ID,
      model: "deepseek-chat",
      requested_thinking: "medium",
      model_request_count: 2,
      run_count: 2,
      duration_ms: 10,
      result: validOtherResult(),
    },
  }),
  runEvent("contract-run-failed", "run.failed", {
    stage: "run",
    status: "failed",
    error: { code: "internal_error", message: "执行失败", stage: "run" },
    data: { trace_available: true },
  }),
];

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
        id: event.event_id,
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
    {
      name: "amount field missing serialized default sign",
      envelope: {
        id: "event-amount-default",
        type: "run.completed",
        data: runEvent("event-amount-default", "run.completed", {
          stage: "run",
          status: "completed",
          usage_delta: emptyUsage(),
          data: {
            conversation_id: CONVERSATION_ID,
            model: "deepseek-chat",
            requested_thinking: "medium",
            model_request_count: 2,
            run_count: 2,
            duration_ms: 10,
            result: {
              result_kind: "financial_statement",
              status: "success",
              document_type: "Balance_Sheet",
              report_info: [],
              periods: [
                {
                  report_year: "2025",
                  fields: [
                    {
                      field_id: "cash",
                      label: "货币资金",
                      row_no: "0001",
                      section: "current_assets",
                      calculation_role: "component",
                      confidence: 90,
                    },
                  ],
                },
              ],
              confidence_score: 90,
            } as unknown as NonNullable<RunEvent["data"]>["result"],
          },
        }),
      },
    },
    {
      name: "validation check missing serialized default missing_fields",
      envelope: {
        id: "event-check-default",
        type: "validation.completed",
        data: runEvent("event-check-default", "validation.completed", {
          stage: "validation",
          status: "completed",
          data: {
            validation: {
              status: "passed",
              checks: [{ name: "平衡校验", status: "passed" }],
              missing_fields: [],
            } as unknown as NonNullable<RunEvent["data"]>["validation"],
          },
        }),
      },
    },
    {
      name: "validation summary missing serialized default missing_fields",
      envelope: {
        id: "event-summary-default",
        type: "validation.completed",
        data: runEvent("event-summary-default", "validation.completed", {
          stage: "validation",
          status: "completed",
          data: {
            validation: {
              status: "passed",
              checks: [],
            } as unknown as NonNullable<RunEvent["data"]>["validation"],
          },
        }),
      },
    },
    {
      name: "section missing serialized default page_indexes",
      envelope: {
        id: "event-section-default",
        type: "run.completed",
        data: runEvent("event-section-default", "run.completed", {
          stage: "run",
          status: "completed",
          usage_delta: emptyUsage(),
          data: {
            conversation_id: CONVERSATION_ID,
            model: "deepseek-chat",
            requested_thinking: "medium",
            model_request_count: 2,
            run_count: 2,
            duration_ms: 10,
            result: {
              ...validOtherResult(),
              sections: [{ title: "经营", content: "稳定", confidence: 90 }],
            } as unknown as NonNullable<RunEvent["data"]>["result"],
          },
        }),
      },
    },
  ])("raises a safe client protocol error for $name", ({ name, envelope }) => {
    const eventData = envelope.data;
    const alignedEnvelope =
      name !== "id mismatch" &&
      typeof eventData === "object" &&
      eventData !== null &&
      "event_id" in eventData &&
      typeof eventData.event_id === "string"
        ? { ...envelope, id: eventData.event_id }
        : envelope;

    expect(() => normalizeRunEventEnvelope(alignedEnvelope)).toThrowError(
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
        id: unknownEvent.event_id,
        type: "backend.extended",
        data: unknownEvent,
      }),
    ).toBeNull();
  });

  it.each(validKnownEvents())(
    "accepts the actual public contract for $event_type",
    (event) => {
      expect(
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toEqual(event);
    },
  );

  it.each(["intent", "extraction"] as const)(
    "accepts stage.completed for backend StageName %s",
    (stage) => {
      const event = runEvent(`completed-stage-${stage}`, "stage.completed", {
        stage,
        status: "completed",
      });

      expect(
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toEqual(event);
    },
  );

  it.each(["run", "router", "validation"] as const)(
    "rejects stage.completed for non-StageSnapshot stage %s",
    (stage) => {
      const event = runEvent(`invalid-completed-stage-${stage}`, "stage.completed", {
        stage,
        status: "completed",
      });

      expect(() =>
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toThrowError(
        expect.objectContaining<Partial<StreamProtocolError>>({
          code: "invalid_run_event",
        }),
      );
    },
  );

  it.each(["pending", "running", "failed", "cancelled", "skipped"] as const)(
    "rejects stage.completed with status %s",
    (status) => {
      const event = runEvent(`invalid-completed-status-${status}`, "stage.completed", {
        stage: "intent",
        status,
      });

      expect(() =>
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toThrowError(
        expect.objectContaining<Partial<StreamProtocolError>>({
          code: "invalid_run_event",
        }),
      );
    },
  );

  it.each([
    {
      name: "run.started missing conversation_id",
      event: runEvent("missing-start-conversation", "run.started", {
        stage: "run",
        status: "running",
        data: { model: "deepseek-chat", requested_thinking: "medium" },
      }),
    },
    {
      name: "run.started missing model",
      event: runEvent("missing-start-model", "run.started", {
        stage: "run",
        status: "running",
        data: {
          conversation_id: CONVERSATION_ID,
          requested_thinking: "medium",
        },
      }),
    },
    {
      name: "run.started missing requested_thinking",
      event: runEvent("missing-start-thinking", "run.started", {
        stage: "run",
        status: "running",
        data: { conversation_id: CONVERSATION_ID, model: "deepseek-chat" },
      }),
    },
    {
      name: "stage.started invalid status",
      event: runEvent("invalid-stage-started", "stage.started", {
        stage: "intent",
        status: "completed",
      }),
    },
    {
      name: "intent.completed missing intent",
      event: runEvent("missing-intent", "intent.completed", {
        stage: "intent",
        status: "completed",
        data: {},
      }),
    },
    {
      name: "skill.selected missing skill_id",
      event: runEvent("missing-skill", "skill.selected", {
        stage: "router",
        status: "completed",
        data: {},
      }),
    },
    {
      name: "capability.loaded missing capability_id",
      event: runEvent("missing-capability", "capability.loaded", {
        stage: "extraction",
        status: "completed",
        data: {},
      }),
    },
    {
      name: "model.request.completed missing usage_delta",
      event: runEvent("missing-model-usage", "model.request.completed", {
        stage: "intent",
        status: "completed",
        data: { model_request_count: 1 },
      }),
    },
    {
      name: "model.request.completed missing model_request_count",
      event: runEvent("missing-model-count", "model.request.completed", {
        stage: "intent",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1 },
        data: {},
      }),
    },
    {
      name: "validation.completed missing validation",
      event: runEvent("missing-validation", "validation.completed", {
        stage: "validation",
        status: "completed",
        data: {},
      }),
    },
    {
      name: "stage.completed invalid status",
      event: runEvent("invalid-stage-completed", "stage.completed", {
        stage: "extraction",
        status: "running",
      }),
    },
    ...[
      "conversation_id",
      "model",
      "requested_thinking",
      "model_request_count",
      "run_count",
      "duration_ms",
      "result",
    ].map((field) => {
      const completed = validKnownEvents().find(
        (event) => event.event_type === "run.completed",
      ) as RunEvent;
      const data = { ...completed.data } as Record<string, unknown>;
      delete data[field];
      return {
        name: `run.completed missing ${field}`,
        event: { ...completed, event_id: `missing-completed-${field}`, data },
      };
    }),
    {
      name: "run.completed missing usage_delta",
      event: (() => {
        const completed = validKnownEvents().find(
          (event) => event.event_type === "run.completed",
        ) as RunEvent;
        return {
          ...completed,
          event_id: "missing-completed-usage",
          usage_delta: undefined,
        };
      })(),
    },
    {
      name: "run.failed missing error",
      event: runEvent("missing-failure-error", "run.failed", {
        stage: "run",
        status: "failed",
      }),
    },
  ])("rejects known event contract violation: $name", ({ event }) => {
    expect(() =>
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
        message: "事件流中的运行事件不一致或不完整",
      }),
    );
  });

  it("rejects tags for non-other IntentResult", () => {
    const event = runEvent("invalid-intent-tags", "intent.completed", {
      stage: "intent",
      status: "completed",
      data: {
        intent: {
          document_type: "Balance_Sheet",
          tags: ["财务信息"],
          confidence: 0.9,
          reason_summary: "资产负债表",
        },
      },
    });

    expect(() =>
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
      }),
    );
  });

  it("models exclude_none business fields as optional", () => {
    const sourceField: SourceField = { name: "企业名称", confidence: 99 };
    const amountField: AmountField = {
      field_id: "cash",
      label: "货币资金",
      row_no: "0001",
      section: "current_assets",
      calculation_role: "component",
      sign: 1,
      confidence: 98,
    };
    const period: StatementPeriod = {
      report_year: "2025",
      fields: [amountField],
    };
    const check: ValidationCheck = {
      name: "平衡校验",
      status: "passed",
      missing_fields: [],
    };

    expect({ sourceField, period, check }).not.toHaveProperty("sourceField.value");
  });

  it.each([
    {
      name: "event_id is not a UUID",
      event: {
        ...validKnownEvents()[0],
        event_id: "not-a-uuid",
      },
      frameId: "not-a-uuid",
    },
    {
      name: "run_id is not a UUID",
      event: { ...validKnownEvents()[0], run_id: "also-not-a-uuid" },
    },
    {
      name: "timestamp is not timezone-aware ISO datetime",
      event: { ...validKnownEvents()[0], timestamp: "yesterday" },
    },
    {
      name: "event message exceeds 500 characters",
      event: { ...validKnownEvents()[0], message: "x".repeat(501) },
    },
    {
      name: "conversation_id is not a UUID",
      event: {
        ...validKnownEvents()[0],
        data: { ...validKnownEvents()[0].data, conversation_id: "bad conversation" },
      },
    },
    {
      name: "model contains spaces",
      event: {
        ...validKnownEvents()[0],
        data: { ...validKnownEvents()[0].data, model: "bad model" },
      },
    },
    {
      name: "skill_id contains spaces",
      event: {
        ...validKnownEvents()[3],
        data: { skill_id: "bad skill" },
      },
    },
    {
      name: "capability_id contains spaces",
      event: {
        ...validKnownEvents()[4],
        data: { capability_id: "bad capability" },
      },
    },
    {
      name: "model_request_count is fractional",
      event: {
        ...validKnownEvents()[5],
        data: { model_request_count: 1.5 },
      },
    },
    {
      name: "PublicError code violates pattern",
      event: {
        ...validKnownEvents()[9],
        error: { code: "Bad-Code", message: "失败", stage: "run" },
      },
    },
    {
      name: "PublicError message exceeds 500 characters",
      event: {
        ...validKnownEvents()[9],
        error: { code: "internal_error", message: "x".repeat(501), stage: "run" },
      },
    },
    {
      name: "IntentResult reason_summary exceeds 300 characters",
      event: {
        ...validKnownEvents()[2],
        data: {
          intent: {
            ...validKnownEvents()[2].data?.intent,
            document_type: "Balance_Sheet",
            tags: [],
            confidence: 0.9,
            reason_summary: "x".repeat(301),
          },
        },
      },
    },
    {
      name: "SourceField name exceeds 200 characters",
      event: completedWithResult("invalid-source-name", {
        ...validFinancialResult(),
        report_info: [{ name: "x".repeat(201), confidence: 90 }],
      }),
    },
    {
      name: "AmountField field_id violates pattern",
      event: completedWithResult("invalid-field-id", {
        ...validFinancialResult(),
        periods: [
          {
            report_year: "2025",
            fields: [{ ...validAmountField(), field_id: "1bad" }],
          },
        ],
      }),
    },
    {
      name: "AmountField label exceeds 200 characters",
      event: completedWithResult("invalid-field-label", {
        ...validFinancialResult(),
        periods: [
          {
            report_year: "2025",
            fields: [{ ...validAmountField(), label: "x".repeat(201) }],
          },
        ],
      }),
    },
    {
      name: "AmountField row_no violates pattern",
      event: completedWithResult("invalid-row-no", {
        ...validFinancialResult(),
        periods: [
          {
            report_year: "2025",
            fields: [{ ...validAmountField(), row_no: "123" }],
          },
        ],
      }),
    },
    {
      name: "StatementPeriod contains duplicate field_id values",
      event: completedWithResult("duplicate-field-id", {
        ...validFinancialResult(),
        periods: [
          {
            report_year: "2025",
            fields: [validAmountField(), { ...validAmountField(), label: "现金" }],
          },
        ],
      }),
    },
  ])("rejects Pydantic-incompatible public event: $name", ({ event, frameId }) => {
    expect(() =>
      normalizeRunEventEnvelope({
        id: frameId ?? event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
        message: "事件流中的运行事件不一致或不完整",
      }),
    );
  });

  it.each(["not-a-decimal", "NaN", "Infinity", "-Infinity"])(
    "rejects invalid AmountField decimal string: %s",
    (value) => {
      const event = completedWithResult(`invalid-amount-${value}`, {
        ...validFinancialResult(),
        periods: [
          {
            report_year: "2025",
            fields: [{ ...validAmountField(), value }],
          },
        ],
      });

      expect(() =>
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toThrowError(
        expect.objectContaining<Partial<StreamProtocolError>>({
          code: "invalid_run_event",
        }),
      );
    },
  );

  it.each([
    ["expected", "not-a-decimal"],
    ["actual", "NaN"],
    ["difference", "Infinity"],
    ["expected", "-Infinity"],
  ] as const)(
    "rejects invalid ValidationCheck %s decimal string: %s",
    (field, value) => {
      const event = runEvent(`invalid-check-${field}-${value}`, "validation.completed", {
        stage: "validation",
        status: "completed",
        data: {
          validation: {
            status: "failed",
            checks: [
              {
                name: "平衡校验",
                status: "failed",
                missing_fields: [],
                [field]: value,
              },
            ],
            missing_fields: [],
          },
        },
      });

      expect(() =>
        normalizeRunEventEnvelope({
          id: event.event_id,
          type: event.event_type,
          data: event,
        }),
      ).toThrowError(
        expect.objectContaining<Partial<StreamProtocolError>>({
          code: "invalid_run_event",
        }),
      );
    },
  );

  it.each([
    "0",
    "-12.34",
    ".5",
    "0.5",
    "1E+3",
    "123456789012345678901234567890.123456789012345678901234567890",
    "1E+1000000",
  ])("accepts finite backend Decimal serialization: %s", (value) => {
    const event = completedWithResult(`valid-amount-${value}`, {
      ...validFinancialResult(),
      periods: [
        {
          report_year: "2025",
          fields: [{ ...validAmountField(), value }],
        },
      ],
    });

    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toEqual(event);
  });

  it("accepts finite Decimal strings in every ValidationCheck decimal field", () => {
    const event = runEvent("valid-check-decimals", "validation.completed", {
      stage: "validation",
      status: "completed",
      data: {
        validation: {
          status: "passed",
          checks: [
            {
              name: "平衡校验",
              status: "passed",
              expected: "-12.34",
              actual: "1E+3",
              difference:
                "123456789012345678901234567890.123456789012345678901234567890",
              missing_fields: [],
            },
          ],
          missing_fields: [],
        },
      },
    });

    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toEqual(event);
  });

  it("keeps SourceField.value as an unrestricted string", () => {
    const event = completedWithResult("source-string-value", {
      ...validFinancialResult(),
      report_info: [
        { name: "企业名称", value: "not-a-decimal", confidence: 99 },
      ],
    });

    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toEqual(event);
  });

  it.each([
    "0001-01-01T00:00:00Z",
    "0099-12-31T23:59:59+08:00",
  ])("accepts timezone-aware timestamp without 0-99 year offset: %s", (timestamp) => {
    const event = { ...validKnownEvents()[0], timestamp };

    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toEqual(event);
  });

  it.each([
    "0001-02-29T00:00:00Z",
    "2026-02-29T00:00:00Z",
    "2026-04-31T00:00:00Z",
    "2026-13-01T00:00:00Z",
  ])("rejects invalid ISO calendar date: %s", (timestamp) => {
    const event = { ...validKnownEvents()[0], timestamp };

    expect(() =>
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toThrowError(
      expect.objectContaining<Partial<StreamProtocolError>>({
        code: "invalid_run_event",
      }),
    );
  });

  it("counts bounded public strings by Unicode code point like Pydantic", () => {
    const event = {
      ...validKnownEvents()[0],
      message: "😀".repeat(500),
    };

    expect(
      normalizeRunEventEnvelope({
        id: event.event_id,
        type: event.event_type,
        data: event,
      }),
    ).toEqual(event);
  });
});

describe("consumeRunEvent", () => {
  it("initializes run identity, model, and requested Thinking from run.started", () => {
    const started = runEvent("event-started", "run.started", {
      data: {
        trace_available: true,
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
      traceRunId: RUN_ID,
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
        trace_available: true,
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
    expect(state.traceRunId).toBe(RUN_ID);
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
      data: { trace_available: true, duration_ms: 50 },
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
    expect(state.traceRunId).toBe(RUN_ID);
  });

  it("does not treat a synthetic terminal identity or event id as a persisted Run", () => {
    const syntheticRunId = "55555555-5555-4555-8555-555555555555";
    const syntheticEventId = "66666666-6666-4666-8666-666666666666";
    const failed = runEvent(syntheticEventId, "run.failed", {
      run_id: syntheticRunId,
      status: "failed",
      error: { code: "internal_error", message: "运行失败", stage: "run" },
      data: { trace_available: false },
    });

    const state = consumeRunEvent(initialRunState(), failed);

    expect(state.runId).toBe(syntheticRunId);
    expect(state.traceRunId).toBeUndefined();
    expect(state.metrics.runId).toBeUndefined();
    expect(state.events[0]?.event_id).toBe(syntheticEventId);
    expect(state.events[0]?.event_id).not.toBe(state.traceRunId);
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

  it("accumulates model request counts across the two fetch Runs and preserves the total on failure", () => {
    const events = [
      runEvent("intent-request-1", "model.request.completed", {
        stage: "intent",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1 },
        data: { model_request_count: 1 },
      }),
      runEvent("intent-request-2", "model.request.completed", {
        stage: "intent",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1 },
        data: { model_request_count: 2 },
      }),
      runEvent("extraction-request-1", "model.request.completed", {
        stage: "extraction",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 1 },
        data: { model_request_count: 1 },
      }),
    ];
    const progressed = events.reduce(consumeRunEvent, initialRunState());

    expect(progressed.metrics.modelRequestCount).toBe(3);

    const completed = consumeRunEvent(
      progressed,
      runEvent("completed-after-two-runs", "run.completed", {
        stage: "run",
        status: "completed",
        usage_delta: { ...emptyUsage(), requests: 4 },
        data: {
          conversation_id: CONVERSATION_ID,
          model: "deepseek-chat",
          requested_thinking: "medium",
          model_request_count: 4,
          run_count: 2,
          duration_ms: 20,
          result: validOtherResult(),
        },
      }),
    );

    expect(completed.metrics.modelRequestCount).toBe(4);

    const failed = consumeRunEvent(
      progressed,
      runEvent("failed-after-two-runs", "run.failed", {
        stage: "extraction",
        status: "failed",
        error: {
          code: "extraction_failed",
          message: "提取失败",
          stage: "extraction",
        },
        usage_delta: { ...emptyUsage(), requests: 3 },
      }),
    );

    expect(failed.metrics.modelRequestCount).toBe(3);
  });

  it("freezes a successful terminal state against a later failure", () => {
    const completed = validKnownEvents().find(
      (event) => event.event_type === "run.completed",
    ) as RunEvent;
    const success = consumeRunEvent(initialRunState(), completed);
    const laterFailure = runEvent("late-failure", "run.failed", {
      stage: "run",
      status: "failed",
      error: { code: "internal_error", message: "迟到失败", stage: "run" },
    });

    expect(consumeRunEvent(success, laterFailure)).toBe(success);
  });

  it("freezes a failed terminal state against a later completion", () => {
    const failure = runEvent("first-failure", "run.failed", {
      stage: "run",
      status: "failed",
      error: { code: "internal_error", message: "执行失败", stage: "run" },
    });
    const failed = consumeRunEvent(initialRunState(), failure);
    const completed = validKnownEvents().find(
      (event) => event.event_type === "run.completed",
    ) as RunEvent;

    expect(consumeRunEvent(failed, completed)).toBe(failed);
  });

  it("binds the first accepted run and ignores foreign run events", () => {
    const active = consumeRunEvent(
      initialRunState(),
      runEvent("run-a-stage", "stage.started", { stage: "intent" }),
    );
    const foreignRunId = "55555555-5555-4555-8555-555555555555";
    const foreignStage = runEvent("run-b-stage", "stage.started", {
      run_id: foreignRunId,
      stage: "extraction",
    });
    const foreignTerminal = {
      ...(validKnownEvents().find(
        (event) => event.event_type === "run.completed",
      ) as RunEvent),
      event_id: eventIdFor("run-b-terminal"),
      run_id: foreignRunId,
    };

    expect(active.runId).toBe(RUN_ID);
    expect(consumeRunEvent(active, foreignStage)).toBe(active);
    expect(consumeRunEvent(active, foreignTerminal)).toBe(active);
  });

  it("ignores run.started after a terminal state without clearing the result", () => {
    const completed = validKnownEvents().find(
      (event) => event.event_type === "run.completed",
    ) as RunEvent;
    const success = consumeRunEvent(initialRunState(), completed);
    const lateStarted = validKnownEvents().find(
      (event) => event.event_type === "run.started",
    ) as RunEvent;

    const finalState = consumeRunEvent(success, {
      ...lateStarted,
      event_id: eventIdFor("late-started"),
    });

    expect(finalState).toBe(success);
    expect(finalState.status).toBe("success");
    expect(finalState.result).toEqual(success.result);
  });
});
