import { describe, expect, it } from "vitest";

import type { RunEvent } from "../types";
import {
  consumeRunEvent,
  initialRunState,
} from "./streamProtocol";

const outputEvent = (overrides: Partial<RunEvent>): RunEvent => ({
  event_id: crypto.randomUUID(),
  run_id: "00000000-0000-4000-8000-000000000001",
  timestamp: "2026-08-02T12:00:00Z",
  event_type: "output.delta",
  stage: "extraction",
  status: "running",
  message: "正在生成结果",
  data: null,
  ...overrides,
} as RunEvent);

describe("generic output stream", () => {
  it("appends a JSON string without parsing partial content", () => {
    const first = consumeRunEvent(
      initialRunState(),
      outputEvent({
        data: {
          result_format: "text",
          partial: true,
          delta: '{"status":',
        },
      }),
    );
    const second = consumeRunEvent(
      first,
      outputEvent({
        event_id: crypto.randomUUID(),
        data: {
          result_format: "text",
          partial: true,
          delta: '"success"}',
        },
      }),
    );

    expect(second.resultFormat).toBe("text");
    expect(second.result).toBe('{"status":"success"}');
    expect(second.resultPartial).toBe(true);
  });

  it("appends text and marks a failed preview as incomplete", () => {
    const first = consumeRunEvent(
      initialRunState(),
      outputEvent({
        event_type: "output.delta",
        data: {
          result_format: "text",
          partial: true,
          delta: "第一段",
        },
      }),
    );
    const second = consumeRunEvent(
      first,
      outputEvent({
        event_id: crypto.randomUUID(),
        event_type: "output.delta",
        data: {
          result_format: "text",
          partial: true,
          delta: "第二段",
        },
      }),
    );
    const failed = consumeRunEvent(
      second,
      outputEvent({
        event_id: crypto.randomUUID(),
        event_type: "run.failed",
        stage: "extraction",
        status: "failed",
        message: "结构化提取失败",
        usage_delta: {
          requests: 1,
          tool_calls: 0,
          input_tokens: 1,
          output_tokens: 1,
          cache_read_tokens: 0,
          cache_write_tokens: 0,
          total_tokens: 2,
        },
        error: {
          code: "extraction_run_failed",
          message: "结构化提取失败",
          stage: "extraction",
        },
        data: {
          model_request_count: 1,
          run_count: 2,
          duration_ms: 10,
        },
      }),
    );

    expect(second.result).toBe("第一段第二段");
    expect(failed.result).toBe("第一段第二段");
    expect(failed.resultPartial).toBe(true);
    expect(failed.previewIncomplete).toBe(true);
  });
});
