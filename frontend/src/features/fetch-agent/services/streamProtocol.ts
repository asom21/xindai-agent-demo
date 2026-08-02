import type {
  EffectiveThinking,
  FetchResult,
  IntentResult,
  PublicError,
  ResultFormat,
  RunEvent,
  RunEventType,
  RunStageName,
  ThinkingLevel,
  UsageSnapshot,
} from "../types";

export interface SseFrame {
  id: string;
  type: string;
  data: unknown;
}

export interface ParsedSseFrames {
  events: SseFrame[];
  buffer: string;
}

export class StreamProtocolError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "StreamProtocolError";
    this.code = code;
  }
}

const PROCESS_EVENT_TYPES = new Set<RunEventType>([
  "stage.started",
  "intent.completed",
  "direct_answer.completed",
  "skill.selected",
  "capability.loaded",
  "model.request.completed",
  "stage.completed",
]);

const PUBLIC_EVENT_TYPES = new Set<RunEventType>([
  "run.started",
  "stage.started",
  "intent.completed",
  "direct_answer.completed",
  "skill.selected",
  "capability.loaded",
  "model.request.completed",
  "stage.completed",
  "output.snapshot",
  "output.delta",
  "run.completed",
  "run.failed",
]);

const ZERO_USAGE: UsageSnapshot = {
  requests: 0,
  tool_calls: 0,
  input_tokens: 0,
  output_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  total_tokens: 0,
};

export const isPublicRunEventType = (value: string): value is RunEventType =>
  PUBLIC_EVENT_TYPES.has(value as RunEventType);

export const parseSseFrames = (
  input: string,
  maxEvents = Number.POSITIVE_INFINITY,
): ParsedSseFrames => {
  const hasTrailingCarriageReturn = input.endsWith("\r");
  const completeInput = hasTrailingCarriageReturn ? input.slice(0, -1) : input;
  const normalized = completeInput
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n");
  const events: SseFrame[] = [];
  let frameStart = 0;

  while (true) {
    const frameEnd = normalized.indexOf("\n\n", frameStart);
    if (frameEnd === -1) {
      break;
    }
    const frame = normalized.slice(frameStart, frameEnd);
    frameStart = frameEnd + 2;
    let id: string | undefined;
    let type: string | undefined;
    const dataLines: string[] = [];

    for (const line of frame.split("\n")) {
      if (!line || line.startsWith(":")) {
        continue;
      }
      const separator = line.indexOf(":");
      const field = separator === -1 ? line : line.slice(0, separator);
      let value = separator === -1 ? "" : line.slice(separator + 1);
      if (value.startsWith(" ")) {
        value = value.slice(1);
      }
      if (field === "id") {
        id = value;
      } else if (field === "event") {
        type = value;
      } else if (field === "data") {
        dataLines.push(value);
      }
    }

    if (!id || !type || dataLines.length === 0) {
      continue;
    }

    try {
      events.push({ id, type, data: JSON.parse(dataLines.join("\n")) });
    } catch {
      throw new StreamProtocolError(
        "invalid_sse_data",
        "事件流数据不是有效的 JSON",
      );
    }
    if (events.length >= maxEvents) {
      break;
    }
  }

  return {
    events,
    buffer:
      normalized.slice(frameStart) + (hasTrailingCarriageReturn ? "\r" : ""),
  };
};

export type FetchRunUiStatus =
  | "idle"
  | "running"
  | "success"
  | "failed"
  | "cancelled";

export interface RunProcessItem {
  eventId: string;
  type: RunEventType;
  stage: RunStageName;
  status: RunEvent["status"];
  message: string;
  timestamp: string;
}

export interface RunMetrics {
  runId?: string;
  durationMs?: number;
  modelRequestCount?: number;
  runCount?: number;
  usage?: UsageSnapshot;
}

export interface FetchRunState {
  events: RunEvent[];
  process: RunProcessItem[];
  status: FetchRunUiStatus;
  runId?: string;
  traceRunId?: string;
  conversationId?: string;
  model?: string;
  requestedThinking?: ThinkingLevel;
  effectiveThinking?: EffectiveThinking;
  intent?: IntentResult;
  selectedSkillId?: string;
  capabilities: string[];
  resultFormat?: ResultFormat;
  result?: FetchResult;
  resultPartial: boolean;
  previewIncomplete: boolean;
  metrics: RunMetrics;
  error?: PublicError;
}

export const initialRunState = (): FetchRunState => ({
  events: [],
  process: [],
  status: "idle",
  capabilities: [],
  resultPartial: false,
  previewIncomplete: false,
  metrics: {},
});

const addUsage = (
  current: UsageSnapshot | undefined,
  delta: UsageSnapshot,
): UsageSnapshot => {
  const previous = current ?? ZERO_USAGE;
  return {
    requests: previous.requests + delta.requests,
    tool_calls: previous.tool_calls + delta.tool_calls,
    input_tokens: previous.input_tokens + delta.input_tokens,
    output_tokens: previous.output_tokens + delta.output_tokens,
    cache_read_tokens: previous.cache_read_tokens + delta.cache_read_tokens,
    cache_write_tokens: previous.cache_write_tokens + delta.cache_write_tokens,
    total_tokens: previous.total_tokens + delta.total_tokens,
  };
};

const terminalMetrics = (
  event: RunEvent,
  previous: RunMetrics,
): RunMetrics => {
  const metrics: RunMetrics = { ...previous };
  if (event.data?.trace_available === true) {
    metrics.runId = event.run_id;
  }
  if (event.data?.duration_ms != null) {
    metrics.durationMs = event.data.duration_ms;
  }
  if (event.data?.model_request_count != null) {
    metrics.modelRequestCount = event.data.model_request_count;
  }
  if (event.data?.run_count != null) {
    metrics.runCount = event.data.run_count;
  }
  if (event.usage_delta) {
    metrics.usage = event.usage_delta;
  }
  return metrics;
};

const totalModelRequestCount = (events: RunEvent[]): number => {
  const countByStage = new Map<RunStageName, number>();
  for (const current of events) {
    if (
      current.event_type !== "model.request.completed" ||
      current.data?.model_request_count == null
    ) {
      continue;
    }
    const previous = countByStage.get(current.stage) ?? 0;
    countByStage.set(
      current.stage,
      Math.max(previous, current.data.model_request_count),
    );
  }
  return [...countByStage.values()].reduce((total, count) => total + count, 0);
};

export const consumeRunEvent = (
  state: FetchRunState,
  event: RunEvent,
): FetchRunState => {
  if (!isPublicRunEventType(event.event_type)) {
    return state;
  }
  if (state.events.some((current) => current.event_id === event.event_id)) {
    return state;
  }
  const activeRunId = state.runId ?? state.events[0]?.run_id;
  if (activeRunId !== undefined && event.run_id !== activeRunId) {
    return state;
  }
  if (
    state.status === "success" ||
    state.status === "failed" ||
    state.status === "cancelled"
  ) {
    return state;
  }

  const next: FetchRunState = {
    ...state,
    events: [...state.events, event],
    process: PROCESS_EVENT_TYPES.has(event.event_type)
      ? [
          ...state.process,
          {
            eventId: event.event_id,
            type: event.event_type,
            stage: event.stage,
            status: event.status,
            message: event.message,
            timestamp: event.timestamp,
          },
        ]
      : state.process,
    metrics: { ...state.metrics },
    runId: activeRunId ?? event.run_id,
    traceRunId:
      state.traceRunId ??
      (event.data?.trace_available === true ? event.run_id : undefined),
  };

  if (
    event.usage_delta &&
    event.event_type !== "run.completed" &&
    event.event_type !== "run.failed"
  ) {
    next.metrics.usage = addUsage(state.metrics.usage, event.usage_delta);
  }
  if (event.event_type === "model.request.completed") {
    next.metrics.modelRequestCount = totalModelRequestCount(next.events);
  } else if (event.data?.model_request_count != null) {
    next.metrics.modelRequestCount = event.data.model_request_count;
  }
  if (event.data?.intent) {
    next.intent = event.data.intent;
  }
  if (event.data?.skill_id) {
    next.selectedSkillId = event.data.skill_id;
  }
  if (
    event.data?.capability_id &&
    !state.capabilities.includes(event.data.capability_id)
  ) {
    next.capabilities = [...state.capabilities, event.data.capability_id];
  }
  if (event.event_type === "run.started") {
    next.status = "running";
    next.runId = event.run_id;
    next.conversationId = event.data?.conversation_id ?? undefined;
    next.model = event.data?.model ?? undefined;
    next.requestedThinking = event.data?.requested_thinking ?? undefined;
    next.effectiveThinking = event.data?.effective_thinking ?? undefined;
    next.error = undefined;
    next.result = undefined;
    next.resultFormat = undefined;
    next.resultPartial = false;
    next.previewIncomplete = false;
  } else if (event.event_type === "output.snapshot") {
    if (event.data?.result_format === "json" && event.data.result != null) {
      next.resultFormat = "json";
      next.result = event.data.result;
      next.resultPartial = true;
      next.previewIncomplete = false;
    }
  } else if (event.event_type === "output.delta") {
    if (
      (event.data?.result_format === "markdown" ||
        event.data?.result_format === "text") &&
      event.data.delta
    ) {
      const previousText =
        state.resultFormat === event.data.result_format &&
        typeof state.result === "string"
          ? state.result
          : "";
      next.resultFormat = event.data.result_format;
      next.result = previousText + event.data.delta;
      next.resultPartial = true;
      next.previewIncomplete = false;
    }
  } else if (event.event_type === "run.completed") {
    next.status = "success";
    next.runId = event.run_id;
    next.conversationId = event.data?.conversation_id ?? next.conversationId;
    next.model = event.data?.model ?? next.model;
    next.requestedThinking = event.data?.requested_thinking ?? next.requestedThinking;
    next.effectiveThinking = event.data?.effective_thinking ?? next.effectiveThinking;
    next.result = event.data?.result ?? undefined;
    next.resultFormat = event.data?.result_format ?? undefined;
    next.resultPartial = false;
    next.previewIncomplete = false;
    next.metrics = terminalMetrics(event, state.metrics);
    next.error = undefined;
  } else if (event.event_type === "run.failed") {
    next.status = event.status === "cancelled" ? "cancelled" : "failed";
    next.runId = event.run_id;
    next.model = event.data?.model ?? next.model;
    next.requestedThinking = event.data?.requested_thinking ?? next.requestedThinking;
    next.effectiveThinking = event.data?.effective_thinking ?? next.effectiveThinking;
    next.metrics = terminalMetrics(event, state.metrics);
    next.previewIncomplete = state.result !== undefined && state.resultPartial;
    next.error = event.error ?? {
      code: "run_failed",
      message: event.message,
      stage: event.stage,
    };
  }

  return next;
};
