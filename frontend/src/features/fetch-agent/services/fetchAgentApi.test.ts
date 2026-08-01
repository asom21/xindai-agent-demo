import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "../../../api/http";
import {
  fetchBalanceSheetExample,
  fetchHealthStatus,
  fetchSkillCatalog,
} from "./fetchAgentApi";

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
});
