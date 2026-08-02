import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "./http";
import type { FetchRunRequest, RunEvent } from "../features/fetch-agent/types";
import { openFetchRun } from "../features/fetch-agent/services/fetchAgentApi";
import { StreamProtocolError } from "../features/fetch-agent/services/streamProtocol";

const validRequest: FetchRunRequest = {
  message: "提取资产负债表",
  document_text: '{"report_year":"2025"}',
  thinking_level: "low",
};
const RUN_ID = "11111111-1111-4111-8111-111111111111";
const CONVERSATION_ID = "22222222-2222-4222-8222-222222222222";
const STREAM_EVENT_ID = "33333333-3333-4333-8333-333333333333";
const CONSUMER_EVENT_ID = "44444444-4444-4444-8444-444444444444";
const TERMINAL_EVENT_ID = "55555555-5555-4555-8555-555555555555";
const EXTRA_EVENT_ID = "66666666-6666-4666-8666-666666666666";

const encodeEvent = (event: RunEvent): Uint8Array =>
  new TextEncoder().encode(
    `id: ${event.event_id}\nevent: ${event.event_type}\ndata: ${JSON.stringify(event)}\n\n`,
  );

const runStartedEvent = (): RunEvent => ({
  event_id: STREAM_EVENT_ID,
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:00Z",
  event_type: "run.started",
  stage: "run",
  status: "running",
  message: "运行开始",
  data: {
    trace_available: true,
    conversation_id: CONVERSATION_ID,
    model: "deepseek-chat",
    requested_thinking: "low",
  },
});

const runFailedEvent = (): RunEvent => ({
  event_id: TERMINAL_EVENT_ID,
  run_id: RUN_ID,
  timestamp: "2026-08-01T08:00:01Z",
  event_type: "run.failed",
  stage: "run",
  status: "failed",
  message: "运行失败",
  usage_delta: {
    requests: 2,
    tool_calls: 1,
    input_tokens: 20,
    output_tokens: 5,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    total_tokens: 25,
  },
  error: {
    code: "run_failed",
    message: "运行失败",
    stage: "run",
  },
  data: {
    trace_available: true,
    model_request_count: 2,
    run_count: 1,
    duration_ms: 1000,
  },
});

const streamResponse = (
  chunks: Uint8Array[],
  contentType = "text/event-stream; charset=utf-8",
): Response =>
  new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) {
          controller.enqueue(chunk);
        }
        controller.close();
      },
    }),
    { headers: { "Content-Type": contentType } },
  );

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("HTTP and fetch Agent stream client", () => {
  it("uses a relative API base by default", () => {
    expect(API_BASE_URL).toBe("/api");
  });

  it("turns JSON error envelopes into safe ApiError instances", async () => {
    const response = new Response(
      JSON.stringify({
        error: {
          code: "model_not_configured",
          message: "模型未配置",
          stage: "run",
        },
      }),
      {
        status: 503,
        headers: { "Content-Type": "application/json" },
      },
    );
    const cancel = vi.spyOn(response.body!, "cancel");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(response),
    );

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject({
      name: "ApiError",
      code: "model_not_configured",
      message: "模型未配置",
      status: 503,
      stage: "run",
    });
    expect(cancel).not.toHaveBeenCalled();
  });

  it("does not expose a non-JSON response body in fallback errors", async () => {
    const cancel = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(
                new TextEncoder().encode("secret upstream stack and payload"),
              );
            },
            cancel,
          }),
          {
            status: 502,
            headers: { "Content-Type": "text/plain" },
          },
        ),
      ),
    );

    let thrown: unknown;
    try {
      await openFetchRun(validRequest, vi.fn());
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(ApiError);
    expect(thrown).toMatchObject({
      code: "http_error",
      message: "请求失败",
      status: 502,
    });
    expect(String(thrown)).not.toContain("secret upstream");
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("does not replace a safe non-JSON ApiError when body cancellation fails", async () => {
    const cancel = vi.fn().mockRejectedValue(new Error("cancel failed"));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(new TextEncoder().encode("secret payload"));
            },
            cancel,
          }),
          {
            status: 502,
            headers: { "Content-Type": "text/plain" },
          },
        ),
      ),
    );

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject({
      name: "ApiError",
      code: "http_error",
      message: "请求失败",
      status: 502,
    });
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("falls back safely when a JSON error envelope violates the public contract", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "upstream_error",
              message: "secret malformed payload",
              stage: "future-stage",
            },
          }),
          {
            status: 502,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    let thrown: unknown;
    try {
      await openFetchRun(validRequest, vi.fn());
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toMatchObject({
      code: "http_error",
      message: "请求失败",
      status: 502,
    });
    expect(String(thrown)).not.toContain("secret malformed payload");
  });

  it("posts JSON with the AbortSignal and incrementally decodes SSE bytes", async () => {
    const event: RunEvent = {
      event_id: STREAM_EVENT_ID,
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:00Z",
      event_type: "stage.started",
      stage: "intent",
      status: "running",
      message: "正在执行",
    };
    const bytes = new TextEncoder().encode(
      `id: ${event.event_id}\nevent: stage.started\ndata: ${JSON.stringify(event)}\n\n`,
    );
    const chineseByteIndex = bytes.findIndex((value) => value > 127);
    const chunks = [
      bytes.slice(0, chineseByteIndex + 1),
      bytes.slice(chineseByteIndex + 1, chineseByteIndex + 3),
      bytes.slice(chineseByteIndex + 3),
      encodeEvent(runFailedEvent()),
    ];
    const fetchMock = vi.fn().mockResolvedValue(streamResponse(chunks));
    vi.stubGlobal("fetch", fetchMock);
    const onEvent = vi.fn();
    const controller = new AbortController();

    await openFetchRun(validRequest, onEvent, controller.signal);

    expect(fetchMock).toHaveBeenCalledWith(`${API_BASE_URL}/agents/fetch/runs`, {
      method: "POST",
      headers: {
        Accept: "text/event-stream",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(validRequest),
      signal: controller.signal,
    });
    expect(onEvent).toHaveBeenCalledTimes(2);
    expect(onEvent).toHaveBeenNthCalledWith(1, event);
    expect(onEvent).toHaveBeenNthCalledWith(2, runFailedEvent());
  });

  it("preserves AbortError cancellation semantics", async () => {
    const abortError = new DOMException("Aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abortError));

    await expect(
      openFetchRun(validRequest, vi.fn(), new AbortController().signal),
    ).rejects.toBe(abortError);
  });

  it("reports every non-empty stream chunk as transport activity without exposing heartbeats as events", async () => {
    const terminal = runFailedEvent();
    const heartbeat = new TextEncoder().encode(": keep-alive\n\n");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        streamResponse([heartbeat, encodeEvent(terminal)]),
      ),
    );
    const onEvent = vi.fn();
    const onActivity = vi.fn();

    await openFetchRun(
      validRequest,
      onEvent,
      undefined,
      { onActivity },
    );

    expect(onActivity).toHaveBeenCalledTimes(2);
    expect(onEvent).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledWith(terminal);
  });

  it("preserves AbortError while reading a non-2xx JSON error envelope", async () => {
    const abortError = new DOMException("Aborted", "AbortError");
    const response = new Response("{}", {
      status: 503,
      headers: { "Content-Type": "application/json" },
    });
    vi.spyOn(response, "json").mockRejectedValue(abortError);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toBe(abortError);
  });

  it("preserves a reader AbortError when cancel also fails and releases the lock", async () => {
    const abortError = new DOMException("Aborted", "AbortError");
    const reader = {
      read: vi.fn().mockRejectedValue(abortError),
      cancel: vi.fn().mockRejectedValue(new Error("cancel failed")),
      releaseLock: vi.fn(),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        headers: new Headers({ "Content-Type": "text/event-stream" }),
        body: { getReader: () => reader },
      }),
    );

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toBe(abortError);
    expect(reader.cancel).toHaveBeenCalledOnce();
    expect(reader.releaseLock).toHaveBeenCalledOnce();
  });

  it.each([
    {
      name: "missing body",
      response: new Response(null, {
        headers: { "Content-Type": "text/event-stream" },
      }),
      expected: { code: "missing_stream_body", message: "响应缺少事件流" },
    },
    {
      name: "invalid content type",
      response: new Response("{}", {
        headers: { "Content-Type": "application/json" },
      }),
      expected: {
        code: "invalid_content_type",
        message: "响应不是事件流",
      },
    },
  ])("returns a stable safe error for $name", async ({ response, expected }) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject(
      expected,
    );
  });

  it("rejects a MIME lookalike and best-effort cancels its body", async () => {
    const response = new Response("secret payload", {
      headers: {
        "Content-Type": "application/text/event-stream+json; charset=utf-8",
      },
    });
    const cancel = vi
      .spyOn(response.body!, "cancel")
      .mockResolvedValue(undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(response),
    );

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject({
      code: "invalid_content_type",
      message: "响应不是事件流",
    });
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("surfaces invalid JSON event data as a safe stream protocol error", async () => {
    const secretPayload = "secret-customer-payload";
    const cancel = vi.fn().mockRejectedValue(new Error("cancel failed"));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(
                new TextEncoder().encode(
                  `id: event-1\nevent: run.started\ndata: {${secretPayload}}\n\n`,
                ),
              );
            },
            cancel,
          }),
          { headers: { "Content-Type": "text/event-stream" } },
        ),
      ),
    );

    let thrown: unknown;
    try {
      await openFetchRun(validRequest, vi.fn());
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(StreamProtocolError);
    expect(thrown).toMatchObject({
      code: "invalid_sse_data",
      message: "事件流数据不是有效的 JSON",
    });
    expect(String(thrown)).not.toContain(secretPayload);
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("cancels the stream without replacing an onEvent consumer error", async () => {
    const event: RunEvent = {
      event_id: CONSUMER_EVENT_ID,
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:00Z",
      event_type: "stage.started",
      stage: "intent",
      status: "running",
      message: "正在执行",
    };
    const cancel = vi.fn().mockRejectedValue(new Error("cancel failed"));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          new ReadableStream<Uint8Array>({
            start(controller) {
              controller.enqueue(
                new TextEncoder().encode(
                  `id: ${event.event_id}\nevent: stage.started\ndata: ${JSON.stringify(event)}\n\n`,
                ),
              );
            },
            cancel,
          }),
          { headers: { "Content-Type": "text/event-stream" } },
        ),
      ),
    );
    const consumerError = new Error("consumer stopped");

    await expect(
      openFetchRun(validRequest, () => {
        throw consumerError;
      }),
    ).rejects.toBe(consumerError);
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("throws a safe incomplete stream error when EOF arrives before a terminal event", async () => {
    const secretMessage = "secret customer input";
    const started = { ...runStartedEvent(), message: secretMessage };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        streamResponse([encodeEvent(started)]),
      ),
    );

    let thrown: unknown;
    try {
      await openFetchRun(validRequest, vi.fn());
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(StreamProtocolError);
    expect(thrown).toMatchObject({
      code: "incomplete_event_stream",
      message: "事件流在运行结束前意外中断",
    });
    expect(String(thrown)).not.toContain(secretMessage);
  });

  it("does not deliver events after the first terminal event in the same chunk", async () => {
    const terminal = runFailedEvent();
    const extra: RunEvent = {
      event_id: EXTRA_EVENT_ID,
      run_id: RUN_ID,
      timestamp: "2026-08-01T08:00:02Z",
      event_type: "stage.started",
      stage: "extraction",
      status: "running",
      message: "不应消费",
    };
    const chunk = new Uint8Array([
      ...encodeEvent(terminal),
      ...encodeEvent(extra),
    ]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(streamResponse([chunk])),
    );
    const onEvent = vi.fn();

    await expect(openFetchRun(validRequest, onEvent)).resolves.toBeUndefined();
    expect(onEvent).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledWith(terminal);
  });

  it("does not parse a malformed complete frame after a terminal event", async () => {
    const terminal = runFailedEvent();
    const secretPayload = "secret-after-terminal";
    const chunk = new Uint8Array([
      ...encodeEvent(terminal),
      ...new TextEncoder().encode(
        `id: ${EXTRA_EVENT_ID}\nevent: stage.started\ndata: {${secretPayload}}\n\n`,
      ),
    ]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(streamResponse([chunk])),
    );
    const onEvent = vi.fn();

    await expect(openFetchRun(validRequest, onEvent)).resolves.toBeUndefined();
    expect(onEvent).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledWith(terminal);
  });

  it("stops reading and best-effort cancels immediately after a terminal event", async () => {
    const terminal = runFailedEvent();
    const reader = {
      read: vi
        .fn()
        .mockResolvedValueOnce({ done: false, value: encodeEvent(terminal) })
        .mockRejectedValue(new Error("read after terminal")),
      cancel: vi.fn().mockRejectedValue(new Error("cancel failed")),
      releaseLock: vi.fn(),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        headers: new Headers({ "Content-Type": "text/event-stream" }),
        body: { getReader: () => reader },
      }),
    );

    await expect(openFetchRun(validRequest, vi.fn())).resolves.toBeUndefined();
    expect(reader.read).toHaveBeenCalledOnce();
    expect(reader.cancel).toHaveBeenCalledOnce();
    expect(reader.releaseLock).toHaveBeenCalledOnce();
  });

  it("ignores an incomplete residual frame after a terminal event", async () => {
    const chunk = new Uint8Array([
      ...encodeEvent(runFailedEvent()),
      ...new TextEncoder().encode(
        'id: secret\nevent: stage.started\ndata: {"secret":"payload"',
      ),
    ]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(streamResponse([chunk])),
    );

    await expect(openFetchRun(validRequest, vi.fn())).resolves.toBeUndefined();
  });
});
