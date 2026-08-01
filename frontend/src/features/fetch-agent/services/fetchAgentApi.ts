import { API_BASE_URL, ApiError, apiErrorFromResponse } from "../../../api/http";
import type {
  FetchRunRequest,
  PublicEventData,
  PublicError,
  RunEvent,
  RunEventStatus,
  RunStageName,
  UsageSnapshot,
} from "../types";
import {
  isPublicRunEventType,
  parseSseFrames,
  type SseFrame,
  StreamProtocolError,
} from "./streamProtocol";

const RUN_STAGES = new Set<RunStageName>([
  "run",
  "intent",
  "router",
  "extraction",
  "validation",
]);

const RUN_EVENT_STATUSES = new Set<RunEventStatus>([
  "pending",
  "running",
  "completed",
  "failed",
  "cancelled",
  "skipped",
]);

const THINKING_LEVELS = new Set(["off", "low", "medium", "high"]);
const EFFECTIVE_THINKING_LEVELS = new Set([
  "provider_default",
  ...THINKING_LEVELS,
]);
const RUN_EVENT_KEYS = new Set([
  "event_id",
  "run_id",
  "timestamp",
  "event_type",
  "stage",
  "status",
  "message",
  "usage_delta",
  "error",
  "data",
]);
const PUBLIC_EVENT_DATA_KEYS = new Set([
  "conversation_id",
  "model",
  "requested_thinking",
  "effective_thinking",
  "intent",
  "skill_id",
  "capability_id",
  "model_request_count",
  "run_count",
  "duration_ms",
  "validation",
  "result",
]);
const USAGE_KEYS: (keyof UsageSnapshot)[] = [
  "requests",
  "tool_calls",
  "input_tokens",
  "output_tokens",
  "cache_read_tokens",
  "cache_write_tokens",
  "total_tokens",
];
const RESULT_KEYS = new Map<string, ReadonlySet<string>>([
  [
    "financial_statement",
    new Set([
      "result_kind",
      "status",
      "document_type",
      "report_info",
      "periods",
      "confidence_score",
      "validation",
      "error_message",
    ]),
  ],
  [
    "account_statement",
    new Set([
      "result_kind",
      "status",
      "document_type",
      "metadata",
      "columns",
      "transactions",
      "confidence_score",
      "validation",
      "error_message",
    ]),
  ],
  [
    "other_material",
    new Set([
      "result_kind",
      "status",
      "document_type",
      "tags",
      "summary",
      "sections",
      "validation",
      "error_message",
    ]),
  ],
]);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const hasOnlyKeys = (
  value: Record<string, unknown>,
  allowed: ReadonlySet<string>,
): boolean => Object.keys(value).every((key) => allowed.has(key));

const isNullableString = (value: unknown): boolean =>
  value === undefined || value === null || typeof value === "string";

const isNullableNonNegativeNumber = (value: unknown): boolean =>
  value === undefined ||
  value === null ||
  (typeof value === "number" && Number.isFinite(value) && value >= 0);

const isUsageSnapshot = (value: unknown): value is UsageSnapshot =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(USAGE_KEYS)) &&
  USAGE_KEYS.every(
    (key) =>
      typeof value[key] === "number" &&
      Number.isInteger(value[key]) &&
      value[key] >= 0,
  );

const isPublicError = (value: unknown): value is PublicError =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(["code", "message", "stage"])) &&
  typeof value.code === "string" &&
  value.code.length > 0 &&
  typeof value.message === "string" &&
  value.message.length > 0 &&
  (value.stage === undefined ||
    value.stage === null ||
    (typeof value.stage === "string" &&
      RUN_STAGES.has(value.stage as RunStageName)));

const isBusinessResult = (value: unknown): boolean => {
  if (!isRecord(value) || typeof value.result_kind !== "string") {
    return false;
  }
  const allowed = RESULT_KEYS.get(value.result_kind);
  if (!allowed || !hasOnlyKeys(value, allowed)) {
    return false;
  }
  if (
    value.status !== "success" &&
    value.status !== "validation_warning"
  ) {
    return false;
  }
  if (typeof value.document_type !== "string") {
    return false;
  }
  if (value.result_kind === "financial_statement") {
    return (
      Array.isArray(value.report_info) &&
      Array.isArray(value.periods) &&
      typeof value.confidence_score === "number"
    );
  }
  if (value.result_kind === "account_statement") {
    return (
      Array.isArray(value.metadata) &&
      Array.isArray(value.columns) &&
      Array.isArray(value.transactions) &&
      typeof value.confidence_score === "number"
    );
  }
  return (
    Array.isArray(value.tags) &&
    typeof value.summary === "string" &&
    Array.isArray(value.sections)
  );
};

const isPublicEventData = (value: unknown): value is PublicEventData => {
  if (!isRecord(value) || !hasOnlyKeys(value, PUBLIC_EVENT_DATA_KEYS)) {
    return false;
  }
  if (
    !isNullableString(value.conversation_id) ||
    !isNullableString(value.model) ||
    !isNullableString(value.skill_id) ||
    !isNullableString(value.capability_id) ||
    !isNullableNonNegativeNumber(value.model_request_count) ||
    !isNullableNonNegativeNumber(value.run_count) ||
    !isNullableNonNegativeNumber(value.duration_ms)
  ) {
    return false;
  }
  if (
    value.requested_thinking !== undefined &&
    value.requested_thinking !== null &&
    (typeof value.requested_thinking !== "string" ||
      !THINKING_LEVELS.has(value.requested_thinking))
  ) {
    return false;
  }
  if (
    value.effective_thinking !== undefined &&
    value.effective_thinking !== null &&
    (typeof value.effective_thinking !== "string" ||
      !EFFECTIVE_THINKING_LEVELS.has(value.effective_thinking))
  ) {
    return false;
  }
  if (
    value.intent !== undefined &&
    value.intent !== null &&
    !isRecord(value.intent)
  ) {
    return false;
  }
  if (
    value.validation !== undefined &&
    value.validation !== null &&
    !isRecord(value.validation)
  ) {
    return false;
  }
  return (
    value.result === undefined ||
    value.result === null ||
    isBusinessResult(value.result)
  );
};

const invalidRunEvent = (): never => {
  throw new StreamProtocolError(
    "invalid_run_event",
    "事件流中的运行事件不一致或不完整",
  );
};

export const normalizeRunEventEnvelope = (frame: SseFrame): RunEvent | null => {
  if (!isRecord(frame.data)) {
    return invalidRunEvent();
  }
  const data = frame.data;
  const requiredStrings = [
    data.event_id,
    data.run_id,
    data.timestamp,
    data.event_type,
    data.stage,
    data.status,
    data.message,
  ];
  if (
    requiredStrings.some(
      (value) => typeof value !== "string" || value.length === 0,
    )
  ) {
    return invalidRunEvent();
  }
  if (frame.id !== data.event_id || frame.type !== data.event_type) {
    return invalidRunEvent();
  }
  if (!isPublicRunEventType(data.event_type as string)) {
    return null;
  }
  if (
    !hasOnlyKeys(data, RUN_EVENT_KEYS) ||
    !RUN_STAGES.has(data.stage as RunStageName) ||
    !RUN_EVENT_STATUSES.has(data.status as RunEventStatus)
  ) {
    return invalidRunEvent();
  }
  if (
    data.usage_delta !== undefined &&
    data.usage_delta !== null &&
    !isUsageSnapshot(data.usage_delta)
  ) {
    return invalidRunEvent();
  }
  if (
    data.error !== undefined &&
    data.error !== null &&
    !isPublicError(data.error)
  ) {
    return invalidRunEvent();
  }
  if (
    data.data !== undefined &&
    data.data !== null &&
    !isPublicEventData(data.data)
  ) {
    return invalidRunEvent();
  }
  return data as unknown as RunEvent;
};

export const openFetchRun = async (
  request: FetchRunRequest,
  onEvent: (event: RunEvent) => void,
  signal?: AbortSignal,
): Promise<void> => {
  const response = await fetch(`${API_BASE_URL}/agents/fetch/runs`, {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(request),
    signal,
  });

  if (!response.ok) {
    throw await apiErrorFromResponse(response);
  }

  const contentType = response.headers.get("Content-Type")?.toLowerCase() ?? "";
  if (!contentType.includes("text/event-stream")) {
    throw new ApiError(
      "invalid_content_type",
      "响应不是事件流",
      response.status,
    );
  }
  if (!response.body) {
    throw new ApiError(
      "missing_stream_body",
      "响应缺少事件流",
      response.status,
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const consumeChunk = (chunk: string): void => {
    if (!chunk) {
      return;
    }
    const parsed = parseSseFrames(buffer + chunk);
    buffer = parsed.buffer;
    for (const frame of parsed.events) {
      const event = normalizeRunEventEnvelope(frame);
      if (event) {
        onEvent(event);
      }
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        consumeChunk(decoder.decode());
        break;
      }
      consumeChunk(decoder.decode(value, { stream: true }));
    }
    // An unterminated final frame remains in buffer and is intentionally ignored.
  } finally {
    reader.releaseLock();
  }
};
