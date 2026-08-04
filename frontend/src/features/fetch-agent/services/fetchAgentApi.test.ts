import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "../../../api/http";
import {
  fetchHealthStatus,
  fetchRunTrace,
  fetchSkillCatalog,
  fetchTestCase,
  fetchTestCaseCatalog,
  normalizeRunEventEnvelope,
} from "./fetchAgentApi";
import type {
  PublicEventData,
  ResultFormat,
  RunEvent,
  RunRecordResponse,
  UsageSnapshot,
} from "../types";

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const skillCatalog = {
  items: [
    "document-type-routing",
    "balance-sheet-extraction",
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "other-material-handling",
  ].map((id, index) => ({
    id,
    description: `Skill ${index + 1}`,
    enabled: true,
    content_hash: `${index + 1}`.repeat(64),
    role: index === 0 ? "intent" : "business",
  })),
};

const futureSkill = {
  id: "future-material-extraction",
  description: "Future Skill",
  enabled: true,
  content_hash: "7".repeat(64),
  role: "business",
};

const runUsage = (overrides: Partial<UsageSnapshot> = {}): UsageSnapshot => ({
  requests: 0,
  tool_calls: 0,
  input_tokens: 0,
  output_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  total_tokens: 0,
  ...overrides,
});
const RUN_ID = "11111111-1111-4111-8111-111111111111";
const RETURNED_RUN_ID = "33333333-3333-4333-8333-333333333333";
const CASED_RUN_ID = "abcdefab-cdef-4abc-8def-abcdefabcdef";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";

const runTrace = (): RunRecordResponse => ({
  run_id: RUN_ID,
  conversation_id: CONVERSATION_ID,
  status: "completed",
  started_at: "2026-08-01T08:00:00Z",
  duration_ms: 1530.5,
  requested_thinking: "low",
  effective_thinking: "provider_default",
  model_name: "deepseek-v4-flash",
  intent: {
    document_type: "Balance_Sheet",
    tag: "",
  },
  decision: {
    decision: "route",
    intent: {
      document_type: "Balance_Sheet",
      tag: "",
    },
  },
  selected_skill_id: "balance-sheet-extraction",
  intent_stage: {
    name: "intent",
    status: "completed",
    duration_ms: 500.25,
    usage: runUsage({ requests: 1, input_tokens: 10, output_tokens: 5, total_tokens: 15 }),
  },
  extraction_stage: {
    name: "extraction",
    status: "completed",
    duration_ms: 900.25,
    usage: runUsage({ requests: 1, tool_calls: 1, input_tokens: 20, output_tokens: 10, cache_read_tokens: 3, cache_write_tokens: 2, total_tokens: 30 }),
  },
  events: [
    {
      event_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:00+00:00",
      event_type: "run.started",
      stage: "run",
      status: "running",
      message: "运行开始",
      usage_delta: null,
      error: null,
      data: {
        trace_available: true,
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "low",
        effective_thinking: "provider_default",
      },
    },
    {
      event_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:02Z",
      event_type: "model.request.completed",
      stage: "intent",
      status: "completed",
      message: "模型请求完成",
      usage_delta: runUsage({ requests: 1, input_tokens: 10, output_tokens: 5, total_tokens: 15 }),
      error: null,
      data: { model_request_count: 1 },
    },
    {
      event_id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:03Z",
      event_type: "skill.selected",
      stage: "router",
      status: "completed",
      message: "Skill 选择完成",
      usage_delta: null,
      error: null,
      data: { skill_id: "balance-sheet-extraction" },
    },
    {
      event_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:04Z",
      event_type: "capability.loaded",
      stage: "extraction",
      status: "completed",
      message: "已加载提取能力",
      usage_delta: null,
      error: null,
      data: { capability_id: "balance-sheet-extraction" },
    },
    {
      event_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:05Z",
      event_type: "model.request.completed",
      stage: "extraction",
      status: "completed",
      message: "模型请求完成",
      usage_delta: runUsage({ requests: 1, tool_calls: 1, input_tokens: 20, output_tokens: 10, cache_read_tokens: 3, cache_write_tokens: 2, total_tokens: 30 }),
      error: null,
      data: { model_request_count: 2 },
    },
    {
      event_id: "88888888-8888-4888-8888-888888888888",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:07Z",
      event_type: "run.completed",
      stage: "run",
      status: "completed",
      message: "运行完成",
      usage_delta: runUsage({ requests: 2, tool_calls: 1, input_tokens: 30, output_tokens: 15, cache_read_tokens: 3, cache_write_tokens: 2, total_tokens: 45 }),
      error: null,
      data: {
        trace_available: true,
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "low",
        effective_thinking: "provider_default",
        model_request_count: 2,
        run_count: 2,
        duration_ms: 1530.5,
        result_format: "text",
        result: "公开摘要",
      },
    },
  ],
  usage: runUsage({ requests: 2, tool_calls: 1, input_tokens: 30, output_tokens: 15, cache_read_tokens: 3, cache_write_tokens: 2, total_tokens: 45 }),
  trace_id: "1".repeat(32),
  span_id: "2".repeat(16),
  logfire_url: `https://logfire.example/runs/${RUN_ID}`,
  error: null,
});

const completedRecordEvent = (): RunEvent =>
  runTrace().events.find((event) => event.event_type === "run.completed")!;

const modelRequestRecordEvent = (): RunEvent =>
  runTrace().events.find(
    (event) => event.event_type === "model.request.completed",
  )!;

const failedRecordEvent = (): RunEvent => ({
  event_id: "77777777-7777-4777-8777-777777777777",
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:08Z",
  event_type: "run.failed",
  stage: "run",
  status: "failed",
  message: "运行失败",
  usage_delta: runUsage({ requests: 1, total_tokens: 8 }),
  error: { code: "run_failed", message: "运行失败", stage: "run" },
  data: {
    trace_available: true,
    model_request_count: 1,
    run_count: 1,
    duration_ms: 50,
  },
});

const normalizeRecordEvent = (current: RunEvent): RunEvent | null =>
  normalizeRunEventEnvelope({
    id: current.event_id,
    type: current.event_type,
    data: current,
  });

const setWarnings = (current: RunEvent, warnings: unknown): RunEvent => {
  (current.data as unknown as Record<string, unknown>).warnings = warnings;
  return current;
};

const serializedEventData = (
  overrides: Partial<PublicEventData> = {},
): PublicEventData => ({
  trace_available: null,
  conversation_id: null,
  model: null,
  requested_thinking: null,
  effective_thinking: null,
  intent: null,
  decision: null,
  skill_id: null,
  capability_id: null,
  model_request_count: null,
  run_count: null,
  duration_ms: null,
  result_format: null,
  result: null,
  ...overrides,
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetch Agent read-only API helpers", () => {
  it("accepts a strict truncation warning on run.completed", () => {
    const completed = setWarnings(completedRecordEvent(), [{
      code: "model_output_truncated",
      message: "模型输出达到长度上限，结果可能不完整",
      stage: "extraction",
    }]);

    expect(normalizeRecordEvent(completed)).toEqual(completed);
  });

  it.each([
    ["empty warning list", []],
    [
      "too many warnings",
      Array.from({ length: 21 }, () => ({
        code: "model_output_truncated",
        message: "结果可能不完整",
        stage: "extraction",
      })),
    ],
    [
      "warning with an extra field",
      [{
        code: "model_output_truncated",
        message: "结果可能不完整",
        stage: "extraction",
        response_body: "SECRET",
      }],
    ],
    [
      "warning with an invalid stage",
      [{
        code: "model_output_truncated",
        message: "结果可能不完整",
        stage: "future-stage",
      }],
    ],
  ])("rejects %s", (_name, warnings) => {
    expect(() => normalizeRecordEvent(
      setWarnings(completedRecordEvent(), warnings),
    )).toThrowError("事件流中的运行事件不一致或不完整");
  });

  it("rejects warnings on a non-terminal event", () => {
    expect(() => normalizeRecordEvent(
      setWarnings(modelRequestRecordEvent(), [{
        code: "model_output_truncated",
        message: "结果可能不完整",
        stage: "extraction",
      }]),
    )).toThrowError("事件流中的运行事件不一致或不完整");
  });

  it("loads test case catalog metadata without bulk content", async () => {
    const payload = {
      items: [{
        id: "balance-sheet",
        name: "资产负债表",
        description: "结构化资产负债表测试材料",
        char_count: 14_541,
      }],
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    await expect(fetchTestCaseCatalog(controller.signal)).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/agents/fetch/test-cases`,
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      }),
    );
  });

  it("loads one test case body on demand without parsing JSON-looking text", async () => {
    const payload = {
      id: "balance-sheet",
      name: "资产负债表",
      content: '{"type":"text","value":"原样正文"}',
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchTestCase("balance-sheet")).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/agents/fetch/test-cases/balance-sheet`,
      expect.objectContaining({ method: "GET" }),
    );
  });

  it.each([
    ["catalog content leak", { items: [{ id: "a", name: "A", description: "B", char_count: 1, content: "secret" }] }],
    ["duplicate id", { items: [
      { id: "a", name: "A", description: "B", char_count: 1 },
      { id: "a", name: "C", description: "D", char_count: 2 },
    ] }],
    ["invalid id", { items: [{ id: "../secret", name: "A", description: "B", char_count: 1 }] }],
    ["invalid count", { items: [{ id: "a", name: "A", description: "B", char_count: 0 }] }],
  ])("rejects malformed test case catalog: %s", async (_name, payload) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchTestCaseCatalog()).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it.each([
    { id: "balance-sheet", name: "资产负债表", content: "" },
    { id: "../secret", name: "资产负债表", content: "正文" },
    { id: "balance-sheet", name: "", content: "正文" },
    { id: "balance-sheet", name: "资产负债表", content: "正文", extra: "secret" },
  ])("rejects malformed test case content %#", async (payload) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchTestCase("balance-sheet")).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it("uses the shared safe HTTP error parser for non-2xx test case responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "test_case_not_found", message: "测试案例不存在" } }, 404),
      ),
    );

    await expect(fetchTestCase("missing")).rejects.toMatchObject({
      code: "test_case_not_found",
      message: "测试案例不存在",
      status: 404,
    });
  });

  it.each([
    ["empty", []],
    ["five items", skillCatalog.items.slice(0, 5)],
    ["six items", skillCatalog.items],
    ["seven items", [...skillCatalog.items, futureSkill]],
    ["disabled item", skillCatalog.items.map((item, index) => index === 1 ? { ...item, enabled: false } : item)],
  ])("accepts a valid dynamic Skill catalog with %s", async (_name, items) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ items })));

    await expect(fetchSkillCatalog()).resolves.toEqual({ items });
  });

  it.each([
    ["extra catalog field", { ...skillCatalog, content: "secret" }],
    ["duplicate id", { items: skillCatalog.items.map((item, index) => index === 5 ? { ...item, id: skillCatalog.items[0].id } : item) }],
    ["unsafe id", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, id: "../secret" } : item) }],
    ["missing enabled", { items: skillCatalog.items.map((item, index) => {
      if (index !== 1) return item;
      const { enabled: _enabled, ...withoutEnabled } = item;
      void _enabled;
      return withoutEnabled;
    }) }],
    ["bad hash", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, content_hash: "secret-hash" } : item) }],
    ["unknown role", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, role: "admin" } : item) }],
    ["legacy material types", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, material_types: ["Balance_Sheet"] } : item) }],
    ["unknown item field", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, content: "secret-skill-body" } : item) }],
  ])("rejects invalid Skill catalog: %s", async (_name, payload) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    let thrown: unknown;
    try {
      await fetchSkillCatalog();
    } catch (error) {
      thrown = error;
    }
    expect(thrown).toMatchObject({ code: "invalid_response", status: 200 });
    expect(String(thrown)).not.toContain("secret");
  });

  it("strictly validates the health response", async () => {
    const health = {
      status: "ok",
      model_configured: true,
      model: "deepseek-v4-flash",
      skill_count: 6,
      storage: "memory",
      streaming: {
        heartbeat_interval_ms: 5_000,
        stale_after_ms: 20_000,
      },
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(health)));

    await expect(fetchHealthStatus()).resolves.toEqual(health);
  });

  it.each([
    { status: "degraded", model_configured: true, model: "m", skill_count: 6, storage: "memory" },
    { status: "ok", model_configured: "yes", model: "m", skill_count: 6, storage: "memory" },
    { status: "ok", model_configured: true, model: " ", skill_count: 6, storage: "memory" },
    { status: "ok", model_configured: true, model: "m", skill_count: -1, storage: "memory" },
    { status: "ok", model_configured: true, model: "m", skill_count: 6, storage: "disk" },
    { status: "ok", model_configured: true, model: "m", skill_count: 6, storage: "memory", input_limits: { fetch_message_max_chars: 1 } },
    { status: "ok", model_configured: true, model: "m", skill_count: 6, storage: "memory", streaming: { heartbeat_interval_ms: 0, stale_after_ms: 20_000 } },
    { status: "ok", model_configured: true, model: "m", skill_count: 6, storage: "memory", streaming: { heartbeat_interval_ms: 5_000, stale_after_ms: -1 } },
    { status: "ok", model_configured: true, model: "m", skill_count: 6, storage: "memory", extra: true },
  ])("rejects malformed health payload %#", async (payload) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchHealthStatus()).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it("fetches a matching run id with JSON Accept and AbortSignal", async () => {
    const payload = runTrace();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    await expect(fetchRunTrace(RUN_ID, controller.signal)).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/runs/${RUN_ID}`,
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      }),
    );
  });

  it("accepts the same UUID when the request uses uppercase and the response is canonical lowercase", async () => {
    const payload = runTrace();
    payload.run_id = CASED_RUN_ID;
    payload.events = payload.events.map((event) => ({
      ...event,
      run_id: CASED_RUN_ID,
    }));
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchRunTrace(CASED_RUN_ID.toUpperCase())).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/runs/${CASED_RUN_ID.toUpperCase()}`,
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("encodes an arbitrary run id but rejects a response with a different identity", async () => {
    const payload = runTrace();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchRunTrace("folder/run id")).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/runs/folder%2Frun%20id`,
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/json" },
      }),
    );
  });

  it("rejects a valid response whose run id does not match the requested run id", async () => {
    const payload = runTrace();
    payload.run_id = RETURNED_RUN_ID;
    payload.events = payload.events.map((event) => ({
      ...event,
      run_id: RETURNED_RUN_ID,
    }));
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchRunTrace(RUN_ID)).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it("preserves run_not_found from the shared safe HTTP error parser", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "run_not_found", message: "运行不存在" } }, 404),
      ),
    );

    await expect(fetchRunTrace(RUN_ID)).rejects.toMatchObject({
      code: "run_not_found",
      status: 404,
    });
  });

  it("accepts backend RunRecord JSON with explicit null optional event data", async () => {
    const source = runTrace();
    const started = source.events.find(
      (event) => event.event_type === "run.started",
    )!;
    const modelRequest = modelRequestRecordEvent();
    const failed = failedRecordEvent();
    const payload: RunRecordResponse = {
      ...source,
      status: "failed",
      duration_ms: 50,
      selected_skill_id: null,
      extraction_stage: null,
      events: [
        {
          ...started,
          data: serializedEventData({
            trace_available: true,
            conversation_id: CONVERSATION_ID,
            model: "deepseek-v4-flash",
            requested_thinking: "low",
            effective_thinking: "provider_default",
          }),
        },
        {
          ...modelRequest,
          data: serializedEventData({ model_request_count: 1 }),
        },
        {
          ...failed,
          data: serializedEventData({
            trace_available: true,
            model: "deepseek-v4-flash",
            requested_thinking: "low",
            effective_thinking: "provider_default",
            model_request_count: 1,
            run_count: 1,
            duration_ms: 50,
          }),
        },
      ],
      usage: runUsage({ requests: 1, total_tokens: 8 }),
      error: { code: "run_failed", message: "运行失败", stage: "run" },
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchRunTrace(RUN_ID)).resolves.toEqual(payload);
  });

  it("rejects a run.completed record event with null terminal snapshots", async () => {
    const payload = runTrace();
    payload.events = [{
      event_id: "77777777-7777-4777-8777-777777777777",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:07Z",
      event_type: "run.completed",
      stage: "run",
      status: "completed",
      message: "处理完成",
      usage_delta: null,
      error: null,
      data: null,
    }];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    await expect(fetchRunTrace(RUN_ID)).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it.each([
    ["run.completed missing usage", () => ({ ...completedRecordEvent(), usage_delta: null })],
    ["run.completed missing data", () => ({ ...completedRecordEvent(), data: null })],
    ["run.completed missing result", () => {
      const completed = completedRecordEvent();
      const data = { ...completed.data };
      delete data.result;
      return { ...completed, data };
    }],
    ["run.completed missing result format", () => {
      const completed = completedRecordEvent();
      const data = { ...completed.data };
      delete data.result_format;
      return { ...completed, data };
    }],
    ["run.completed result format mismatch", () => ({
      ...completedRecordEvent(),
      data: {
        ...completedRecordEvent().data,
        result_format: "json" as unknown as ResultFormat,
      },
    })],
    ["run.completed wrong stage", () => ({ ...completedRecordEvent(), stage: "extraction" as const })],
    ["run.completed wrong status", () => ({ ...completedRecordEvent(), status: "failed" as const })],
    ["run.completed has error", () => ({
      ...completedRecordEvent(),
      error: { code: "run_failed", message: "运行失败", stage: "run" as const },
    })],
    ["run.completed request count mismatch", () => {
      const completed = completedRecordEvent();
      return { ...completed, data: { ...completed.data, model_request_count: 1 } };
    }],
    ["run.failed missing usage", () => ({ ...failedRecordEvent(), usage_delta: null })],
    ["run.failed missing data", () => ({ ...failedRecordEvent(), data: null })],
    ["run.failed missing error", () => ({ ...failedRecordEvent(), error: null })],
    ["run.failed wrong status", () => ({ ...failedRecordEvent(), status: "completed" as const })],
    ["run.failed has result", () => ({
      ...failedRecordEvent(),
      data: {
        ...failedRecordEvent().data,
        result: completedRecordEvent().data?.result,
      },
    })],
    ["run.failed request count mismatch", () => ({
      ...failedRecordEvent(),
      data: { ...failedRecordEvent().data, model_request_count: 2 },
    })],
    ["model request wrong stage", () => ({ ...modelRequestRecordEvent(), stage: "router" as const })],
    ["model request wrong status", () => ({ ...modelRequestRecordEvent(), status: "running" as const })],
    ["model request has zero request delta", () => ({
      ...modelRequestRecordEvent(),
      usage_delta: { ...modelRequestRecordEvent().usage_delta!, requests: 0 },
    })],
    ["model request has multiple request delta", () => ({
      ...modelRequestRecordEvent(),
      usage_delta: { ...modelRequestRecordEvent().usage_delta!, requests: 2 },
    })],
    ["model request count is zero", () => ({
      ...modelRequestRecordEvent(),
      data: { ...modelRequestRecordEvent().data, model_request_count: 0 },
    })],
    ["model request has error", () => ({
      ...modelRequestRecordEvent(),
      error: { code: "run_failed", message: "运行失败", stage: "intent" as const },
    })],
    ["model request has result", () => ({
      ...modelRequestRecordEvent(),
      data: {
        ...modelRequestRecordEvent().data,
        result: completedRecordEvent().data?.result,
      },
    })],
  ] satisfies Array<[string, () => RunEvent]>)(
    "rejects invalid RunRecord event contract: %s",
    async (_name, makeEvent) => {
      const payload = runTrace();
      payload.events = [makeEvent()];
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

      await expect(fetchRunTrace(RUN_ID)).rejects.toMatchObject({
        code: "invalid_response",
        status: 200,
      });
    },
  );

  it.each([
    ["extra top-level field", { ...runTrace(), secret_payload: "SECRET-TOP" }],
    ["invalid run UUID", { ...runTrace(), run_id: "not-a-uuid" }],
    ["invalid conversation UUID", { ...runTrace(), conversation_id: "not-a-uuid" }],
    ["timezone-naive started_at", { ...runTrace(), started_at: "2026-08-01T08:00:00" }],
    ["invalid calendar timestamp", { ...runTrace(), started_at: "2026-02-30T08:00:00Z" }],
    ["negative duration", { ...runTrace(), duration_ms: -1 }],
    ["fractional usage", { ...runTrace(), usage: { ...runTrace().usage, requests: 1.5 } }],
    ["extra usage field", { ...runTrace(), usage: { ...runTrace().usage, secret: 1 } }],
    ["wrong stage name", { ...runTrace(), intent_stage: { ...runTrace().intent_stage!, name: "extraction" } }],
    ["invalid stage status", { ...runTrace(), extraction_stage: { ...runTrace().extraction_stage!, status: "skipped" } }],
    ["event run id mismatch", { ...runTrace(), events: runTrace().events.map((item, index) => index === 0 ? { ...item, run_id: CONVERSATION_ID } : item) }],
    ["event has extra field", { ...runTrace(), events: runTrace().events.map((item, index) => index === 0 ? { ...item, secret: "SECRET-EVENT" } : item) }],
    ["removed public validation field", { ...runTrace(), validation: { status: "passed" } }],
    ["javascript URL", { ...runTrace(), logfire_url: "javascript:alert(1)" }],
    ["data URL", { ...runTrace(), logfire_url: "data:text/html,secret" }],
    ["credential URL", { ...runTrace(), logfire_url: "https://user:password@logfire.example/run" }],
    ["relative URL", { ...runTrace(), logfire_url: "/trace/run" }],
    ["invalid error code", { ...runTrace(), error: { code: "INVALID", message: "公开消息", stage: "run" } }],
    ["invalid error stage", { ...runTrace(), error: { code: "run_failed", message: "公开消息", stage: "database" } }],
    ["extra error field", { ...runTrace(), error: { code: "run_failed", message: "公开消息", stage: "run", secret: "SECRET-ERROR" } }],
  ])("strictly rejects malformed run trace: %s", async (_name, payload) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(payload)));

    let thrown: unknown;
    try {
      await fetchRunTrace(RUN_ID);
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(ApiError);
    expect(thrown).toMatchObject({ code: "invalid_response", status: 200 });
    expect(String(thrown)).not.toContain("SECRET");
    expect(String(thrown)).not.toContain(JSON.stringify(payload));
  });
});
