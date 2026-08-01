import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "../../../api/http";
import {
  fetchBalanceSheetExample,
  fetchHealthStatus,
  fetchRunTrace,
  fetchSkillCatalog,
} from "./fetchAgentApi";
import type { RunRecordResponse, UsageSnapshot } from "../types";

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
    material_types: index === 0 ? ["Balance_Sheet", "other"] : [],
  })),
};

const futureSkill = {
  id: "future-material-extraction",
  description: "Future Skill",
  enabled: true,
  content_hash: "7".repeat(64),
  role: "business",
  material_types: ["other"],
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
  requested_thinking: "medium",
  effective_thinking: "provider_default",
  model_name: "deepseek-v4-flash",
  intent: {
    document_type: "Balance_Sheet",
    tags: [],
    confidence: 0.98,
    reason_summary: "识别为资产负债表",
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
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "medium",
        effective_thinking: "provider_default",
      },
    },
    {
      event_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:01Z",
      event_type: "capability.loaded",
      stage: "intent",
      status: "completed",
      message: "已加载意图能力",
      usage_delta: null,
      error: null,
      data: { capability_id: "document-type-routing" },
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
      event_id: "99999999-9999-4999-8999-999999999999",
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:06Z",
      event_type: "validation.completed",
      stage: "validation",
      status: "completed",
      message: "校验完成",
      usage_delta: null,
      error: null,
      data: {
        validation: {
          status: "passed",
          checks: [{
            name: "资产 = 负债 + 所有者权益",
            status: "passed",
            expected: "100",
            actual: "100",
            difference: "0",
            missing_fields: [],
          }],
          missing_fields: [],
        },
      },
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
        conversation_id: CONVERSATION_ID,
        model: "deepseek-v4-flash",
        requested_thinking: "medium",
        effective_thinking: "provider_default",
        model_request_count: 2,
        run_count: 2,
        duration_ms: 1530.5,
        result: {
          result_kind: "other_material",
          status: "success",
          document_type: "other",
          tags: [],
          summary: "公开摘要",
          sections: [],
        },
      },
    },
  ],
  usage: runUsage({ requests: 2, tool_calls: 1, input_tokens: 30, output_tokens: 15, cache_read_tokens: 3, cache_write_tokens: 2, total_tokens: 45 }),
  validation: {
    status: "passed",
    checks: [{
      name: "资产 = 负债 + 所有者权益",
      status: "passed",
      expected: "100",
      actual: "100",
      difference: "0",
      missing_fields: [],
    }],
    missing_fields: [],
  },
  trace_id: "1".repeat(32),
  span_id: "2".repeat(16),
  logfire_url: `https://logfire.example/runs/${RUN_ID}`,
  error: null,
});

const holeWithExtraKey = new Array(1);
Object.defineProperty(holeWithExtraKey, "extra", {
  value: 1,
  enumerable: true,
});

const customPrototypeArray = [1];
Object.setPrototypeOf(customPrototypeArray, Object.create(Array.prototype));

const nullPrototypeArray = [1];
Object.setPrototypeOf(nullPrototypeArray, null);

const nullPrototypeObject = Object.assign(Object.create(null), { value: 1 });

const arrayWithSymbol = [1];
Object.defineProperty(arrayWithSymbol, Symbol("secret-symbol"), {
  value: 2,
  enumerable: true,
});

const arrayWithNonEnumerableIndex = new Array(1);
Object.defineProperty(arrayWithNonEnumerableIndex, "0", {
  value: 1,
  enumerable: false,
});

const throwingObject = new Proxy(
  {},
  {
    ownKeys() {
      throw new Error("secret-proxy-payload");
    },
  },
);

const revokedArray = Proxy.revocable([1], {});
revokedArray.revoke();

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetch Agent read-only API helpers", () => {
  it("loads a finite JSON object or array example with AbortSignal", async () => {
    const payload = [{ report_year: "2025", value: 1.25 }];
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    await expect(fetchBalanceSheetExample(controller.signal)).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/examples/fetch/balance-sheet`,
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      }),
    );
  });

  it.each([
    ["primitive", "secret-example"],
    ["non-finite", [{ amount: Number.POSITIVE_INFINITY }]],
    ["unknown value", [{ value: undefined }]],
    ["non-plain object", { created_at: new Date("2026-08-01T00:00:00Z") }],
    ["sparse array", new Array(1)],
    ["hole plus extra enumerable key", holeWithExtraKey],
    ["custom array prototype", customPrototypeArray],
    ["null array prototype", nullPrototypeArray],
    ["null object prototype", nullPrototypeObject],
    ["extra symbol key", arrayWithSymbol],
    ["non-enumerable array index", arrayWithNonEnumerableIndex],
    ["throwing object reflection", throwingObject],
    ["revoked array proxy", revokedArray.proxy],
  ])("rejects malformed example %s without retaining its payload", async (_name, payload) => {
    const response = jsonResponse({});
    vi.spyOn(response, "json").mockResolvedValue(payload);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    let thrown: unknown;
    try {
      await fetchBalanceSheetExample();
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(ApiError);
    expect(thrown).toMatchObject({ code: "invalid_response", status: 200 });
    expect(String(thrown)).not.toContain("secret-example");
  });

  it("uses the shared safe HTTP error parser for non-2xx example responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "temporarily_unavailable", message: "请稍后重试" } }, 503),
      ),
    );

    await expect(fetchBalanceSheetExample()).rejects.toMatchObject({
      code: "temporarily_unavailable",
      message: "请稍后重试",
      status: 503,
    });
  });

  it("preserves AbortError thrown while decoding JSON", async () => {
    const abortError = new DOMException("Aborted", "AbortError");
    const response = jsonResponse({});
    vi.spyOn(response, "json").mockRejectedValue(abortError);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    await expect(fetchBalanceSheetExample()).rejects.toBe(abortError);
  });

  it.each([
    ["empty", []],
    ["five items", skillCatalog.items.slice(0, 5)],
    ["six items", skillCatalog.items],
    ["seven items", [...skillCatalog.items, futureSkill]],
  ])("accepts a valid dynamic Skill catalog with %s", async (_name, items) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ items })));

    await expect(fetchSkillCatalog()).resolves.toEqual({ items });
  });

  it.each([
    ["extra catalog field", { ...skillCatalog, content: "secret" }],
    ["duplicate id", { items: skillCatalog.items.map((item, index) => index === 5 ? { ...item, id: skillCatalog.items[0].id } : item) }],
    ["unsafe id", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, id: "../secret" } : item) }],
    ["disabled", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, enabled: false } : item) }],
    ["bad hash", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, content_hash: "secret-hash" } : item) }],
    ["unknown role", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, role: "admin" } : item) }],
    ["duplicate material", { items: skillCatalog.items.map((item, index) => index === 1 ? { ...item, material_types: ["Balance_Sheet", "Balance_Sheet"] } : item) }],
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

  it("accepts RunRecord events allowed by the backend schema without SSE-only terminal data", async () => {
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

    await expect(fetchRunTrace(RUN_ID)).resolves.toEqual(payload);
  });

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
    ["invalid validation status", { ...runTrace(), validation: { ...runTrace().validation!, status: "unknown" } }],
    ["non-decimal validation value", { ...runTrace(), validation: { ...runTrace().validation!, checks: [{ ...runTrace().validation!.checks[0], actual: "not-a-number" }] } }],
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
