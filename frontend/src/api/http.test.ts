import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError } from "./http";
import type { FetchRunRequest, RunEvent } from "../features/fetch-agent/types";
import { openFetchRun } from "../features/fetch-agent/services/fetchAgentApi";
import { StreamProtocolError } from "../features/fetch-agent/services/streamProtocol";

const validRequest: FetchRunRequest = {
  message: "提取资产负债表",
  document_payload: { report_year: "2025" },
  thinking_level: "medium",
};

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
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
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
        ),
      ),
    );

    await expect(openFetchRun(validRequest, vi.fn())).rejects.toMatchObject({
      name: "ApiError",
      code: "model_not_configured",
      message: "模型未配置",
      status: 503,
      stage: "run",
    });
  });

  it("does not expose a non-JSON response body in fallback errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("secret upstream stack and payload", {
          status: 502,
          headers: { "Content-Type": "text/plain" },
        }),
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
      event_id: "event-1",
      run_id: "11111111-1111-4111-8111-111111111111",
      timestamp: "2026-08-01T08:00:00Z",
      event_type: "stage.started",
      stage: "intent",
      status: "running",
      message: "正在执行",
    };
    const bytes = new TextEncoder().encode(
      `id: event-1\nevent: stage.started\ndata: ${JSON.stringify(event)}\n\n`,
    );
    const chineseByteIndex = bytes.findIndex((value) => value > 127);
    const chunks = [
      bytes.slice(0, chineseByteIndex + 1),
      bytes.slice(chineseByteIndex + 1, chineseByteIndex + 3),
      bytes.slice(chineseByteIndex + 3),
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
    expect(onEvent).toHaveBeenCalledOnce();
    expect(onEvent).toHaveBeenCalledWith(event);
  });

  it("preserves AbortError cancellation semantics", async () => {
    const abortError = new DOMException("Aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abortError));

    await expect(
      openFetchRun(validRequest, vi.fn(), new AbortController().signal),
    ).rejects.toBe(abortError);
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
      event_id: "event-consumer",
      run_id: "11111111-1111-4111-8111-111111111111",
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
                  `id: event-consumer\nevent: stage.started\ndata: ${JSON.stringify(event)}\n\n`,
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

  it("safely ignores an incomplete trailing frame when the stream ends", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        streamResponse([
          new TextEncoder().encode(
            'id: event-1\nevent: run.started\ndata: {"event_id":"event-1"',
          ),
        ]),
      ),
    );
    const onEvent = vi.fn();

    await expect(openFetchRun(validRequest, onEvent)).resolves.toBeUndefined();
    expect(onEvent).not.toHaveBeenCalled();
  });
});
