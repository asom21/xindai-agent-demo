import { API_BASE_URL, ApiError, apiErrorFromResponse } from "../../../api/http";
import type {
  FetchRunRequest,
  PublicEventData,
  PublicError,
  RunEvent,
  RunEventStatus,
  RunEventType,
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
const MATERIAL_TYPES = new Set([
  "Valueadded_invoice",
  "Common_invoice",
  "Quota_invoice",
  "Taxi_invoice",
  "Train_ticket",
  "ID_Card",
  "Business_License",
  "Balance_Sheet",
  "Cash_Flow_Statement",
  "Income_Statement",
  "Bank_Statement",
  "Alipay_Statement",
  "WeChatPay_Statement",
  "other",
]);
const OTHER_TAGS = new Set([
  "主体与股权信息",
  "治理与人员信息",
  "经营与产品信息",
  "合作与资信信息",
  "财务信息",
]);
const SOURCE_FIELD_KEYS = new Set(["name", "value", "confidence", "bbox"]);
const AMOUNT_FIELD_KEYS = new Set([
  "field_id",
  "label",
  "row_no",
  "section",
  "calculation_role",
  "sign",
  "value",
  "confidence",
  "bbox",
]);
const STATEMENT_SECTIONS = new Set([
  "current_assets",
  "noncurrent_assets",
  "current_liabilities",
  "noncurrent_liabilities",
  "equity",
  "balance_sheet_reconciliation",
  "operating_cash_flow",
  "investing_cash_flow",
  "financing_cash_flow",
  "cash_reconciliation",
  "income_statement",
  "other",
]);
const CALCULATION_ROLES = new Set([
  "header",
  "component",
  "subtotal",
  "total",
  "memo",
]);
const ACTIVE_STAGES = new Set<RunStageName>([
  "intent",
  "extraction",
  "validation",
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

const isStringArray = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

const isConfidence = (value: unknown): boolean =>
  typeof value === "number" &&
  Number.isInteger(value) &&
  value >= 0 &&
  value <= 100;

const isBoundingBox = (value: unknown): boolean =>
  Array.isArray(value) &&
  value.length === 4 &&
  value.every((item) => typeof item === "number" && Number.isFinite(item)) &&
  value[2] >= value[0] &&
  value[3] >= value[1];

const isSourceField = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, SOURCE_FIELD_KEYS) &&
  typeof value.name === "string" &&
  value.name.length > 0 &&
  isConfidence(value.confidence) &&
  (value.value === undefined || value.value === null || typeof value.value === "string") &&
  (value.bbox === undefined || value.bbox === null || isBoundingBox(value.bbox));

const isAmountField = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, AMOUNT_FIELD_KEYS) &&
  typeof value.field_id === "string" &&
  typeof value.label === "string" &&
  typeof value.row_no === "string" &&
  typeof value.section === "string" &&
  STATEMENT_SECTIONS.has(value.section) &&
  typeof value.calculation_role === "string" &&
  CALCULATION_ROLES.has(value.calculation_role) &&
  (value.sign === -1 || value.sign === 1) &&
  (value.value === undefined || value.value === null || typeof value.value === "string") &&
  isConfidence(value.confidence) &&
  (value.bbox === undefined || value.bbox === null || isBoundingBox(value.bbox));

const isStatementPeriod = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(["report_year", "report_date", "fields"])) &&
  typeof value.report_year === "string" &&
  /^[0-9]{4}$/.test(value.report_year) &&
  (value.report_date === undefined ||
    value.report_date === null ||
    typeof value.report_date === "string") &&
  Array.isArray(value.fields) &&
  value.fields.every(isAmountField);

const isValidationCheck = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(
    value,
    new Set(["name", "status", "expected", "actual", "difference", "missing_fields"]),
  ) &&
  typeof value.name === "string" &&
  value.name.length > 0 &&
  (value.status === "passed" ||
    value.status === "failed" ||
    value.status === "skipped") &&
  (value.expected === undefined ||
    value.expected === null ||
    typeof value.expected === "string") &&
  (value.actual === undefined ||
    value.actual === null ||
    typeof value.actual === "string") &&
  (value.difference === undefined ||
    value.difference === null ||
    typeof value.difference === "string") &&
  isStringArray(value.missing_fields);

const isValidationSummary = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(["status", "checks", "missing_fields"])) &&
  (value.status === "passed" ||
    value.status === "failed" ||
    value.status === "partial") &&
  Array.isArray(value.checks) &&
  value.checks.every(isValidationCheck) &&
  isStringArray(value.missing_fields);

const isIntentResult = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(
    value,
    new Set(["document_type", "tags", "confidence", "reason_summary"]),
  ) &&
  typeof value.document_type === "string" &&
  MATERIAL_TYPES.has(value.document_type) &&
  Array.isArray(value.tags) &&
  value.tags.every((tag) => typeof tag === "string" && OTHER_TAGS.has(tag)) &&
  typeof value.confidence === "number" &&
  Number.isFinite(value.confidence) &&
  value.confidence >= 0 &&
  value.confidence <= 1 &&
  typeof value.reason_summary === "string" &&
  value.reason_summary.length > 0 &&
  (value.document_type === "other" || value.tags.length === 0);

const hasValidOptionalResultFields = (value: Record<string, unknown>): boolean =>
  (value.validation === undefined ||
    value.validation === null ||
    isValidationSummary(value.validation)) &&
  (value.error_message === undefined ||
    value.error_message === null ||
    typeof value.error_message === "string");

const isTransactionRow = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(["row_index", "cells"])) &&
  typeof value.row_index === "number" &&
  Number.isInteger(value.row_index) &&
  value.row_index > 0 &&
  Array.isArray(value.cells) &&
  value.cells.length > 0 &&
  value.cells.every(isSourceField);

const isExtractedSection = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, new Set(["title", "content", "confidence", "page_indexes"])) &&
  typeof value.title === "string" &&
  typeof value.content === "string" &&
  isConfidence(value.confidence) &&
  Array.isArray(value.page_indexes) &&
  value.page_indexes.every(
    (pageIndex) => typeof pageIndex === "number" && Number.isInteger(pageIndex),
  );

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
  if (!hasValidOptionalResultFields(value)) {
    return false;
  }
  if (value.result_kind === "financial_statement") {
    return (
      (value.document_type === "Balance_Sheet" ||
        value.document_type === "Cash_Flow_Statement" ||
        value.document_type === "Income_Statement") &&
      Array.isArray(value.report_info) &&
      value.report_info.every(isSourceField) &&
      Array.isArray(value.periods) &&
      value.periods.length > 0 &&
      value.periods.every(isStatementPeriod) &&
      isConfidence(value.confidence_score)
    );
  }
  if (value.result_kind === "account_statement") {
    return (
      (value.document_type === "Bank_Statement" ||
        value.document_type === "Alipay_Statement" ||
        value.document_type === "WeChatPay_Statement") &&
      Array.isArray(value.metadata) &&
      value.metadata.every(isSourceField) &&
      Array.isArray(value.columns) &&
      value.columns.length > 0 &&
      value.columns.every((column) => typeof column === "string") &&
      Array.isArray(value.transactions) &&
      value.transactions.every(isTransactionRow) &&
      isConfidence(value.confidence_score)
    );
  }
  return (
    value.document_type === "other" &&
    Array.isArray(value.tags) &&
    value.tags.every((tag) => typeof tag === "string" && OTHER_TAGS.has(tag)) &&
    typeof value.summary === "string" &&
    Array.isArray(value.sections) &&
    value.sections.every(isExtractedSection)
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
    !isIntentResult(value.intent)
  ) {
    return false;
  }
  if (
    value.validation !== undefined &&
    value.validation !== null &&
    !isValidationSummary(value.validation)
  ) {
    return false;
  }
  return (
    value.result === undefined ||
    value.result === null ||
    isBusinessResult(value.result)
  );
};

type EventContractGuard = (event: RunEvent) => boolean;

const hasRequiredString = (value: unknown): value is string =>
  typeof value === "string" && value.length > 0;

const hasRequiredNonNegativeInteger = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value >= 0;

const hasRequiredNonNegativeNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

const EVENT_CONTRACT_GUARDS: Record<RunEventType, EventContractGuard> = {
  "run.started": (event) =>
    event.stage === "run" &&
    event.status === "running" &&
    hasRequiredString(event.data?.conversation_id) &&
    hasRequiredString(event.data?.model) &&
    hasRequiredString(event.data?.requested_thinking),
  "stage.started": (event) =>
    ACTIVE_STAGES.has(event.stage) && event.status === "running",
  "intent.completed": (event) =>
    event.stage === "intent" &&
    event.status === "completed" &&
    event.data?.intent != null,
  "skill.selected": (event) =>
    event.stage === "router" &&
    event.status === "completed" &&
    hasRequiredString(event.data?.skill_id),
  "capability.loaded": (event) =>
    (event.stage === "intent" || event.stage === "extraction") &&
    event.status === "completed" &&
    hasRequiredString(event.data?.capability_id),
  "model.request.completed": (event) =>
    (event.stage === "intent" || event.stage === "extraction") &&
    event.status === "completed" &&
    event.usage_delta != null &&
    hasRequiredNonNegativeInteger(event.data?.model_request_count),
  "validation.completed": (event) =>
    event.stage === "validation" &&
    event.status === "completed" &&
    event.data?.validation != null,
  "stage.completed": (event) =>
    (event.stage === "intent" || event.stage === "extraction") &&
    event.status === "completed",
  "run.completed": (event) =>
    event.stage === "run" &&
    event.status === "completed" &&
    event.usage_delta != null &&
    hasRequiredString(event.data?.conversation_id) &&
    hasRequiredString(event.data?.model) &&
    hasRequiredString(event.data?.requested_thinking) &&
    hasRequiredNonNegativeInteger(event.data?.model_request_count) &&
    hasRequiredNonNegativeInteger(event.data?.run_count) &&
    hasRequiredNonNegativeNumber(event.data?.duration_ms) &&
    event.data?.result != null,
  "run.failed": (event) =>
    (event.status === "failed" || event.status === "cancelled") &&
    event.error != null,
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
  const event = data as unknown as RunEvent;
  if (!EVENT_CONTRACT_GUARDS[event.event_type](event)) {
    return invalidRunEvent();
  }
  return event;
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
  } catch (error) {
    try {
      await reader.cancel();
    } catch {
      // Preserve the original cancellation, protocol, or consumer error.
    }
    throw error;
  } finally {
    reader.releaseLock();
  }
};
