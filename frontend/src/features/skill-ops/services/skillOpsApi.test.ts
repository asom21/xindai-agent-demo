import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "../../../api/http";
import type { RunEvent } from "../../fetch-agent/types";
import {
  createFetchSkill,
  fetchOpsSkill,
  fetchOpsSkillCatalog,
  openFetchDebugRun,
  saveFetchSkill,
} from "./skillOpsApi";

const jsonResponse = (body: unknown, status = 200) => new Response(
  JSON.stringify(body),
  { status, headers: { "Content-Type": "application/json" } },
);

const skill = {
  id: "id-card-extraction",
  description: "居民身份证结构化提取",
  content_hash: "a".repeat(64),
  builtin: true,
  role: "business" as const,
  enabled: true,
};

afterEach(() => vi.unstubAllGlobals());

describe("skillOpsApi", () => {
  it("loads the catalog and self-described Skill detail", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        intent_skill_id: "document-type-routing",
        items: [skill],
      }))
      .mockResolvedValueOnce(jsonResponse({ ...skill, body: "# 身份证提取" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchOpsSkillCatalog()).resolves.toMatchObject({ items: [skill] });
    await expect(fetchOpsSkill(skill.id)).resolves.toMatchObject({
      body: "# 身份证提取",
      enabled: true,
    });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      `${API_BASE_URL}/ops/fetch-skills`,
      `${API_BASE_URL}/ops/fetch-skills/id-card-extraction`,
    ]);
  });

  it("creates and saves Skill drafts with the optimistic-lock hash", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ ...skill, body: "# 新建" }, 201))
      .mockResolvedValueOnce(jsonResponse({ ...skill, body: "# 已保存" }));
    vi.stubGlobal("fetch", fetchMock);

    await createFetchSkill({
      skill_id: skill.id,
      description: skill.description,
      body: "# 新建",
      enabled: true,
    });
    await saveFetchSkill(skill.id, {
      description: skill.description,
      body: "# 已保存",
      enabled: false,
      expected_hash: skill.content_hash,
    });

    expect(JSON.parse(fetchMock.mock.calls[1]?.[1]?.body as string)).toEqual({
      description: skill.description,
      body: "# 已保存",
      enabled: false,
      expected_hash: skill.content_hash,
    });
  });

  it("preserves the backend conflict error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      error: {
        code: "skill_edit_conflict",
        message: "Skill 配置已被其他修改覆盖，请刷新后重试",
      },
    }, 409)));

    await expect(saveFetchSkill(skill.id, {
      description: skill.description,
      body: "# 冲突",
      enabled: true,
      expected_hash: skill.content_hash,
    })).rejects.toEqual(expect.objectContaining<Partial<ApiError>>({
      code: "skill_edit_conflict",
      status: 409,
    }));
  });

  it("streams a draft debug run and forwards the unsaved overrides", async () => {
    const event: RunEvent = {
      event_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      run_id: "11111111-1111-4111-8111-111111111111",
      timestamp: "2026-08-01T08:00:00Z",
      event_type: "decision.completed",
      stage: "intent",
      status: "completed",
      message: "意图识别完成",
      data: {
        decision: {
          decision: "route",
          intent: {
            document_type: "ID_Card",
            tag: "",
          },
        },
      },
    };
    const terminal: RunEvent = {
      ...event,
      event_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      event_type: "run.completed",
      stage: "run",
      status: "completed",
      message: "运行完成",
      usage_delta: {
        requests: 2,
        tool_calls: 0,
        input_tokens: 10,
        output_tokens: 5,
        cache_read_tokens: 0,
        cache_write_tokens: 0,
        total_tokens: 15,
      },
      data: {
        trace_available: true,
        conversation_id: "22222222-2222-4222-8222-222222222222",
        model: "deepseek-v4-flash",
        requested_thinking: "low",
        effective_thinking: "low",
        model_request_count: 2,
        run_count: 2,
        duration_ms: 100,
        result_format: "text",
        result: "调试完成",
      },
    };
    const frame = (value: RunEvent) =>
      `id: ${value.event_id}\nevent: ${value.event_type}\ndata: ${JSON.stringify(value)}\n\n`;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(
      frame(event) + frame(terminal),
      { headers: { "Content-Type": "text/event-stream" } },
    )));
    const received: RunEvent[] = [];

    await openFetchDebugRun({
      message: "身份证调试材料",
      thinking_level: "low",
      skill_override: {
        skill_id: skill.id,
        description: "草稿说明",
        body: "# 未保存草稿",
        enabled: false,
      },
    }, (current) => received.push(current));

    expect(received).toEqual([event, terminal]);
    const request = vi.mocked(fetch).mock.calls[0]?.[1];
    expect(JSON.parse(request?.body as string)).toMatchObject({
      skill_override: { body: "# 未保存草稿", enabled: false },
    });
  });
});
