import {
  API_BASE_URL,
  ApiError,
  apiErrorFromResponse,
  cancelResponseBody,
  responseMimeType,
} from "../../../api/http";
import type {
  FetchRunRequest,
  FetchResult,
  FetchTestCaseCatalog,
  FetchTestCaseContent,
  FetchTestCaseMetadata,
  HealthStatus,
  PublicEventData,
  PublicError,
  RunEvent,
  RunEventStatus,
  RunEventType,
  RunRecordResponse,
  RunStageName,
  StageSnapshot,
  SkillCatalogResponse,
  SkillMetadata,
  UsageSnapshot,
} from "../types";
import { countCodePoints } from "../utils/text";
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
]);

const RUN_EVENT_STATUSES = new Set<RunEventStatus>([
  "pending",
  "running",
  "completed",
  "failed",
  "cancelled",
  "skipped",
]);

const THINKING_LEVELS = new Set(["off", "low", "high"]);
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
  "trace_available",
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
  "result_format",
  "result",
  "partial",
  "delta",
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
const RESULT_FORMATS = new Set(["json", "markdown", "text"]);
const DIRECT_ANSWER_KEYS = new Set([
  "result_type",
  "reason",
  "answer",
  "detected_document_type",
]);
const DIRECT_ANSWER_REQUIRED_KEYS = new Set([
  "result_type",
  "reason",
  "answer",
]);
const DIRECT_ANSWER_REASONS = new Set([
  "chat",
  "missing_document",
  "out_of_scope",
  "unsupported_material",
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
const ACTIVE_STAGES = new Set<RunStageName>([
  "intent",
  "extraction",
]);
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ISO_TIMESTAMP_PATTERN =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/;
const MODEL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:/-]*$/;
const SKILL_CAPABILITY_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const PUBLIC_ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]*$/;
const SKILL_ID_PATTERN = /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/;
const SKILL_HASH_PATTERN = /^[0-9a-f]{64}$/;
const SKILL_ROLES = new Set(["intent", "business"]);
const SKILL_CATALOG_KEYS = new Set(["items"]);
const SKILL_ITEM_KEYS = new Set([
  "id",
  "description",
  "enabled",
  "content_hash",
  "role",
  "material_types",
]);
const HEALTH_KEYS = new Set([
  "status",
  "model_configured",
  "model",
  "skill_count",
  "storage",
  "streaming",
]);
const STREAMING_HEALTH_KEYS = new Set([
  "heartbeat_interval_ms",
  "stale_after_ms",
]);
const TEST_CASE_CATALOG_KEYS = new Set(["items"]);
const TEST_CASE_METADATA_KEYS = new Set([
  "id",
  "name",
  "description",
  "char_count",
]);
const TEST_CASE_CONTENT_KEYS = new Set(["id", "name", "content"]);
const TEST_CASE_ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const RUN_RECORD_KEYS = new Set([
  "run_id",
  "conversation_id",
  "status",
  "started_at",
  "duration_ms",
  "requested_thinking",
  "effective_thinking",
  "model_name",
  "intent",
  "selected_skill_id",
  "intent_stage",
  "extraction_stage",
  "events",
  "usage",
  "trace_id",
  "span_id",
  "logfire_url",
  "error",
]);
const STAGE_SNAPSHOT_KEYS = new Set(["name", "status", "duration_ms", "usage"]);
const RUN_STATUSES = new Set(["pending", "running", "completed", "failed", "cancelled"]);
const STAGE_STATUSES = new Set(["pending", "running", "completed", "failed", "cancelled"]);
const TRACE_ID_PATTERN = /^[0-9a-f]{32}$/;
const SPAN_ID_PATTERN = /^[0-9a-f]{16}$/;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isAbortError = (value: unknown): boolean =>
  (value instanceof DOMException && value.name === "AbortError") ||
  (isRecord(value) && value.name === "AbortError");

const hasOnlyKeys = (
  value: Record<string, unknown>,
  allowed: ReadonlySet<string>,
): boolean => Object.keys(value).every((key) => allowed.has(key));

const hasExactKeys = (
  value: Record<string, unknown>,
  expected: ReadonlySet<string>,
): boolean =>
  Object.keys(value).length === expected.size &&
  [...expected].every((key) => Object.prototype.hasOwnProperty.call(value, key));

const isNonEmptyString = (value: unknown): value is string =>
  typeof value === "string" && value.length > 0;

const isPatternString = (value: unknown, pattern: RegExp): value is string =>
  typeof value === "string" && pattern.test(value);

const isBoundedString = (
  value: unknown,
  minLength: number,
  maxLength: number,
  pattern?: RegExp,
): value is string => {
  if (typeof value !== "string") {
    return false;
  }
  const codePointLength = countCodePoints(value);
  return (
    codePointLength >= minLength &&
    codePointLength <= maxLength &&
    (pattern === undefined || pattern.test(value))
  );
};

const invalidResponse = (status: number): never => {
  throw new ApiError(
    "invalid_response",
    "服务响应格式无效",
    status,
  );
};

const fetchJson = async (
  path: string,
  signal?: AbortSignal,
): Promise<{ payload: unknown; status: number }> => {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw await apiErrorFromResponse(response);
  }
  try {
    return { payload: await response.json(), status: response.status };
  } catch (error) {
    if (isAbortError(error)) {
      throw error;
    }
    return invalidResponse(response.status);
  }
};

const isSkillMetadata = (value: unknown): value is SkillMetadata => {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, SKILL_ITEM_KEYS) ||
    !isBoundedString(value.id, 1, 200, SKILL_ID_PATTERN) ||
    typeof value.description !== "string" ||
    value.description.trim().length === 0 ||
    value.enabled !== true ||
    !isPatternString(value.content_hash, SKILL_HASH_PATTERN) ||
    typeof value.role !== "string" ||
    !SKILL_ROLES.has(value.role) ||
    !Array.isArray(value.material_types)
  ) {
    return false;
  }
  const materialTypes = value.material_types;
  return (
    materialTypes.every(
      (materialType) =>
        typeof materialType === "string" && MATERIAL_TYPES.has(materialType),
    ) && new Set(materialTypes).size === materialTypes.length
  );
};

const isStreamingHealthStatus = (
  value: unknown,
): value is HealthStatus["streaming"] =>
  isRecord(value) &&
  hasOnlyKeys(value, STREAMING_HEALTH_KEYS) &&
  typeof value.heartbeat_interval_ms === "number" &&
  Number.isInteger(value.heartbeat_interval_ms) &&
  value.heartbeat_interval_ms > 0 &&
  typeof value.stale_after_ms === "number" &&
  Number.isInteger(value.stale_after_ms) &&
  value.stale_after_ms > 0;

const isHealthStatus = (value: unknown): value is HealthStatus =>
  isRecord(value) &&
  hasOnlyKeys(value, HEALTH_KEYS) &&
  value.status === "ok" &&
  typeof value.model_configured === "boolean" &&
  isBoundedString(value.model, 1, 200) &&
  value.model.trim().length > 0 &&
  typeof value.skill_count === "number" &&
  Number.isInteger(value.skill_count) &&
  value.skill_count >= 0 &&
  value.storage === "memory" &&
  isStreamingHealthStatus(value.streaming);

const isTestCaseMetadata = (value: unknown): value is FetchTestCaseMetadata =>
  isRecord(value) &&
  hasExactKeys(value, TEST_CASE_METADATA_KEYS) &&
  isBoundedString(value.id, 1, 200, TEST_CASE_ID_PATTERN) &&
  isBoundedString(value.name, 1, 120) &&
  value.name.trim().length > 0 &&
  isBoundedString(value.description, 1, 300) &&
  value.description.trim().length > 0 &&
  typeof value.char_count === "number" &&
  Number.isInteger(value.char_count) &&
  value.char_count > 0;

const isTestCaseContent = (value: unknown): value is FetchTestCaseContent =>
  isRecord(value) &&
  hasExactKeys(value, TEST_CASE_CONTENT_KEYS) &&
  isBoundedString(value.id, 1, 200, TEST_CASE_ID_PATTERN) &&
  isBoundedString(value.name, 1, 120) &&
  value.name.trim().length > 0 &&
  typeof value.content === "string" &&
  countCodePoints(value.content) > 0;

const isUuid = (value: unknown): value is string =>
  typeof value === "string" && UUID_PATTERN.test(value);

const isTimezoneAwareIsoTimestamp = (value: unknown): value is string => {
  if (typeof value !== "string") {
    return false;
  }
  const match = ISO_TIMESTAMP_PATTERN.exec(value);
  if (!match) {
    return false;
  }
  const [, yearText, monthText, dayText, hourText, minuteText, secondText, zone] =
    match;
  const year = Number(yearText);
  const month = Number(monthText);
  const day = Number(dayText);
  const hour = Number(hourText);
  const minute = Number(minuteText);
  const second = Number(secondText);
  const isLeapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const daysInMonth = [
    31,
    isLeapYear ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31,
  ];
  if (
    year < 1 ||
    month < 1 ||
    month > 12 ||
    day < 1 ||
    day > daysInMonth[month - 1] ||
    hour > 23 ||
    minute > 59 ||
    second > 59
  ) {
    return false;
  }
  if (zone !== "Z") {
    const offsetHour = Number(zone.slice(1, 3));
    const offsetMinute = Number(zone.slice(4, 6));
    if (offsetHour > 23 || offsetMinute > 59) {
      return false;
    }
  }
  return true;
};

const isNullableUuid = (value: unknown): boolean =>
  value === undefined || value === null || isUuid(value);

const isNullableBoolean = (value: unknown): boolean =>
  value === undefined || value === null || typeof value === "boolean";

const isNullableBoundedString = (
  value: unknown,
  minLength: number,
  maxLength: number,
  pattern: RegExp,
): boolean =>
  value === undefined ||
  value === null ||
  isBoundedString(value, minLength, maxLength, pattern);

const isNullableNonNegativeInteger = (value: unknown): boolean =>
  value === undefined ||
  value === null ||
  (typeof value === "number" && Number.isInteger(value) && value >= 0);

const isNullableNonNegativeNumber = (value: unknown): boolean =>
  value === undefined ||
  value === null ||
  (typeof value === "number" && Number.isFinite(value) && value >= 0);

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
  isBoundedString(value.reason_summary, 1, 300) &&
  (value.document_type === "other" || value.tags.length === 0);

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
  isBoundedString(value.code, 1, 100, PUBLIC_ERROR_CODE_PATTERN) &&
  isBoundedString(value.message, 1, 500) &&
  (value.stage === undefined ||
    value.stage === null ||
    (typeof value.stage === "string" &&
      RUN_STAGES.has(value.stage as RunStageName)));

const isStageSnapshot = (
  value: unknown,
  expectedName: StageSnapshot["name"],
): value is StageSnapshot =>
  isRecord(value) &&
  hasExactKeys(value, STAGE_SNAPSHOT_KEYS) &&
  value.name === expectedName &&
  typeof value.status === "string" &&
  STAGE_STATUSES.has(value.status) &&
  (value.duration_ms === null ||
    (typeof value.duration_ms === "number" &&
      Number.isFinite(value.duration_ms) &&
      value.duration_ms >= 0)) &&
  isUsageSnapshot(value.usage);

const isSafeHttpUrl = (value: unknown): value is string => {
  if (
    typeof value !== "string" ||
    value.length === 0 ||
    value.length > 2_083 ||
    value.trim() !== value
  ) {
    return false;
  }
  try {
    const url = new URL(value);
    return (
      (url.protocol === "http:" || url.protocol === "https:") &&
      url.hostname.length > 0 &&
      url.username === "" &&
      url.password === ""
    );
  } catch {
    return false;
  }
};

const isDirectAnswerResult = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, DIRECT_ANSWER_KEYS) &&
  [...DIRECT_ANSWER_REQUIRED_KEYS].every((key) =>
    Object.prototype.hasOwnProperty.call(value, key),
  ) &&
  value.result_type === "direct_answer" &&
  typeof value.reason === "string" &&
  DIRECT_ANSWER_REASONS.has(value.reason) &&
  isNonEmptyString(value.answer) &&
  (value.detected_document_type === undefined ||
    value.detected_document_type === null ||
    (typeof value.detected_document_type === "string" &&
      MATERIAL_TYPES.has(value.detected_document_type)));

const isFetchResult = (value: unknown): value is FetchResult =>
  typeof value === "string" || isRecord(value);

const isResultFormat = (value: unknown): boolean =>
  typeof value === "string" && RESULT_FORMATS.has(value);

const resultMatchesFormat = (result: FetchResult, format: unknown): boolean => {
  if (!isResultFormat(format)) {
    return false;
  }
  if (isDirectAnswerResult(result)) {
    return format === "text";
  }
  if (typeof result === "string") {
    return format === "markdown" || format === "text";
  }
  return format === "json";
};

const isPublicEventData = (value: unknown): value is PublicEventData => {
  if (!isRecord(value) || !hasOnlyKeys(value, PUBLIC_EVENT_DATA_KEYS)) {
    return false;
  }
  if (
    !isNullableBoolean(value.trace_available) ||
    !isNullableUuid(value.conversation_id) ||
    !isNullableBoundedString(value.model, 1, 200, MODEL_PATTERN) ||
    !isNullableBoundedString(
      value.skill_id,
      1,
      200,
      SKILL_CAPABILITY_PATTERN,
    ) ||
    !isNullableBoundedString(
      value.capability_id,
      1,
      200,
      SKILL_CAPABILITY_PATTERN,
    ) ||
    !isNullableNonNegativeInteger(value.model_request_count) ||
    !isNullableNonNegativeInteger(value.run_count) ||
    !isNullableNonNegativeNumber(value.duration_ms) ||
    !isNullableBoolean(value.partial) ||
    (value.delta !== undefined &&
      value.delta !== null &&
      typeof value.delta !== "string")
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
    value.result_format !== undefined &&
    value.result_format !== null &&
    !isResultFormat(value.result_format)
  ) {
    return false;
  }
  return (
    value.result === undefined ||
    value.result === null ||
    isFetchResult(value.result)
  );
};

type EventContractGuard = (event: RunEvent) => boolean;

const hasRequiredString = (value: unknown): value is string =>
  typeof value === "string" && value.length > 0;

const hasRequiredNonNegativeInteger = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value >= 0;

const hasRequiredPositiveInteger = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value > 0;

const hasRequiredNonNegativeNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

const EVENT_CONTRACT_GUARDS: Record<RunEventType, EventContractGuard> = {
  "run.started": (event) =>
    event.stage === "run" &&
    event.status === "running" &&
    event.data?.trace_available === true &&
    hasRequiredString(event.data?.conversation_id) &&
    hasRequiredString(event.data?.model) &&
    hasRequiredString(event.data?.requested_thinking),
  "stage.started": (event) =>
    ACTIVE_STAGES.has(event.stage) && event.status === "running",
  "intent.completed": (event) =>
    event.stage === "intent" &&
    event.status === "completed" &&
    event.data?.intent != null,
  "direct_answer.completed": (event) =>
    event.stage === "router" &&
    event.status === "completed",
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
    event.usage_delta.requests === 1 &&
    hasRequiredPositiveInteger(event.data?.model_request_count) &&
    event.error == null,
  "stage.completed": (event) =>
    ACTIVE_STAGES.has(event.stage) && event.status === "completed",
  "output.snapshot": (event) =>
    event.stage === "extraction" &&
    event.status === "running" &&
    event.usage_delta == null &&
    event.error == null &&
    event.data?.result_format === "json" &&
    event.data.partial === true &&
    isRecord(event.data.result) &&
    event.data.delta == null,
  "output.delta": (event) =>
    event.stage === "extraction" &&
    event.status === "running" &&
    event.usage_delta == null &&
    event.error == null &&
    (event.data?.result_format === "markdown" ||
      event.data?.result_format === "text") &&
    event.data.partial === true &&
    isNonEmptyString(event.data.delta) &&
    event.data.result == null,
  "run.completed": (event) =>
    event.stage === "run" &&
    event.status === "completed" &&
    event.data?.trace_available === true &&
    event.usage_delta != null &&
    hasRequiredString(event.data?.conversation_id) &&
    hasRequiredString(event.data?.model) &&
    hasRequiredString(event.data?.requested_thinking) &&
    hasRequiredNonNegativeInteger(event.data?.model_request_count) &&
    hasRequiredNonNegativeInteger(event.data?.run_count) &&
    hasRequiredNonNegativeNumber(event.data?.duration_ms) &&
    event.data?.result != null &&
    resultMatchesFormat(event.data.result, event.data.result_format) &&
    event.data.partial == null &&
    event.data.delta == null &&
    event.data.model_request_count === event.usage_delta.requests &&
    event.error == null,
  "run.failed": (event) =>
    (event.status === "failed" || event.status === "cancelled") &&
    typeof event.data?.trace_available === "boolean" &&
    event.usage_delta != null &&
    hasRequiredNonNegativeInteger(event.data?.model_request_count) &&
    hasRequiredNonNegativeInteger(event.data?.run_count) &&
    hasRequiredNonNegativeNumber(event.data?.duration_ms) &&
    event.data.model_request_count === event.usage_delta.requests &&
    event.data.result == null &&
    event.data.result_format == null &&
    event.data.partial == null &&
    event.data.delta == null &&
    event.error != null,
};

const hasNonNullResult = (event: RunEvent): boolean =>
  event.data?.result != null;

const hasValidEventContract = (event: RunEvent): boolean =>
  (event.event_type === "run.completed" ||
    event.event_type === "output.snapshot" ||
    !hasNonNullResult(event)) &&
  EVENT_CONTRACT_GUARDS[event.event_type](event);

const isRunRecordEvent = (value: unknown, runId: string): value is RunEvent => {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, RUN_EVENT_KEYS) ||
    !isUuid(value.event_id) ||
    value.run_id !== runId ||
    !isTimezoneAwareIsoTimestamp(value.timestamp) ||
    typeof value.event_type !== "string" ||
    !isPublicRunEventType(value.event_type) ||
    typeof value.stage !== "string" ||
    !RUN_STAGES.has(value.stage as RunStageName) ||
    typeof value.status !== "string" ||
    !RUN_EVENT_STATUSES.has(value.status as RunEventStatus) ||
    !isBoundedString(value.message, 1, 500) ||
    (value.usage_delta !== undefined &&
      value.usage_delta !== null &&
      !isUsageSnapshot(value.usage_delta)) ||
    (value.error !== undefined && value.error !== null && !isPublicError(value.error)) ||
    (value.data !== undefined && value.data !== null && !isPublicEventData(value.data))
  ) {
    return false;
  }
  return hasValidEventContract(value as unknown as RunEvent);
};

const isRunRecordResponse = (
  value: unknown,
  expectedRunId: string,
): value is RunRecordResponse => {
  if (!isRecord(value) || !hasExactKeys(value, RUN_RECORD_KEYS)) {
    return false;
  }
  const runId = value.run_id;
  if (
    !isUuid(runId) ||
    !isUuid(expectedRunId) ||
    runId.toLowerCase() !== expectedRunId.toLowerCase() ||
    !isUuid(value.conversation_id) ||
    typeof value.status !== "string" ||
    !RUN_STATUSES.has(value.status) ||
    !isTimezoneAwareIsoTimestamp(value.started_at) ||
    (value.duration_ms !== null &&
      (typeof value.duration_ms !== "number" ||
        !Number.isFinite(value.duration_ms) ||
        value.duration_ms < 0)) ||
    typeof value.requested_thinking !== "string" ||
    !THINKING_LEVELS.has(value.requested_thinking) ||
    (value.effective_thinking !== null &&
      (typeof value.effective_thinking !== "string" ||
        !EFFECTIVE_THINKING_LEVELS.has(value.effective_thinking))) ||
    !isBoundedString(value.model_name, 1, 200) ||
    (value.intent !== null && !isIntentResult(value.intent)) ||
    (value.selected_skill_id !== null &&
      !isBoundedString(value.selected_skill_id, 1, 200)) ||
    (value.intent_stage !== null && !isStageSnapshot(value.intent_stage, "intent")) ||
    (value.extraction_stage !== null &&
      !isStageSnapshot(value.extraction_stage, "extraction")) ||
    !Array.isArray(value.events) ||
    !value.events.every((event) => isRunRecordEvent(event, runId)) ||
    !isUsageSnapshot(value.usage) ||
    (value.trace_id !== null && !isPatternString(value.trace_id, TRACE_ID_PATTERN)) ||
    (value.span_id !== null && !isPatternString(value.span_id, SPAN_ID_PATTERN)) ||
    (value.logfire_url !== null && !isSafeHttpUrl(value.logfire_url)) ||
    (value.error !== null && !isPublicError(value.error))
  ) {
    return false;
  }
  return true;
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
  if (
    !isUuid(data.event_id) ||
    !isUuid(data.run_id) ||
    !isTimezoneAwareIsoTimestamp(data.timestamp) ||
    !isNonEmptyString(data.event_type) ||
    !isNonEmptyString(data.stage) ||
    !isNonEmptyString(data.status) ||
    !isBoundedString(data.message, 1, 500)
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
  if (!hasValidEventContract(event)) {
    return invalidRunEvent();
  }
  return event;
};

export const fetchTestCaseCatalog = async (
  signal?: AbortSignal,
): Promise<FetchTestCaseCatalog> => {
  const { payload, status } = await fetchJson(
    "/agents/fetch/test-cases",
    signal,
  );
  if (
    !isRecord(payload) ||
    !hasExactKeys(payload, TEST_CASE_CATALOG_KEYS) ||
    !Array.isArray(payload.items) ||
    !payload.items.every(isTestCaseMetadata) ||
    new Set(payload.items.map((item) => item.id)).size !== payload.items.length
  ) {
    return invalidResponse(status);
  }
  return { items: payload.items };
};

export const fetchTestCase = async (
  caseId: string,
  signal?: AbortSignal,
): Promise<FetchTestCaseContent> => {
  const { payload, status } = await fetchJson(
    `/agents/fetch/test-cases/${encodeURIComponent(caseId)}`,
    signal,
  );
  if (!isTestCaseContent(payload) || payload.id !== caseId) {
    return invalidResponse(status);
  }
  return payload;
};

export const fetchSkillCatalog = async (
  signal?: AbortSignal,
): Promise<SkillCatalogResponse> => {
  const { payload, status } = await fetchJson("/agents/fetch/skills", signal);
  if (
    !isRecord(payload) ||
    !hasOnlyKeys(payload, SKILL_CATALOG_KEYS) ||
    !Array.isArray(payload.items) ||
    !payload.items.every(isSkillMetadata)
  ) {
    return invalidResponse(status);
  }
  const items = payload.items;
  if (new Set(items.map((item) => item.id)).size !== items.length) {
    return invalidResponse(status);
  }
  return { items };
};

export const fetchHealthStatus = async (
  signal?: AbortSignal,
): Promise<HealthStatus> => {
  const { payload, status } = await fetchJson("/health", signal);
  if (!isHealthStatus(payload)) {
    return invalidResponse(status);
  }
  return payload;
};

export const fetchRunTrace = async (
  runId: string,
  signal?: AbortSignal,
): Promise<RunRecordResponse> => {
  const { payload, status } = await fetchJson(
    `/runs/${encodeURIComponent(runId)}`,
    signal,
  );
  try {
    if (!isRunRecordResponse(payload, runId)) {
      return invalidResponse(status);
    }
  } catch {
    return invalidResponse(status);
  }
  return payload;
};

export const openFetchRun = async (
  request: FetchRunRequest,
  onEvent: (event: RunEvent) => void,
  signal?: AbortSignal,
  options?: { onActivity?: () => void },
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

  if (responseMimeType(response) !== "text/event-stream") {
    await cancelResponseBody(response);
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
  let receivedTerminal = false;

  const consumeChunk = (chunk: string): void => {
    if (!chunk || receivedTerminal) {
      return;
    }
    buffer += chunk;
    while (!receivedTerminal) {
      const parsed = parseSseFrames(buffer, 1);
      buffer = parsed.buffer;
      const frame = parsed.events[0];
      if (!frame) {
        break;
      }
      const event = normalizeRunEventEnvelope(frame);
      if (event) {
        onEvent(event);
        if (
          event.event_type === "run.completed" ||
          event.event_type === "run.failed"
        ) {
          receivedTerminal = true;
        }
      }
    }
  };

  try {
    while (!receivedTerminal) {
      const { done, value } = await reader.read();
      if (done) {
        consumeChunk(decoder.decode());
        break;
      }
      if (value.byteLength > 0) {
        options?.onActivity?.();
      }
      consumeChunk(decoder.decode(value, { stream: true }));
    }
    if (!receivedTerminal) {
      throw new StreamProtocolError(
        "incomplete_event_stream",
        "事件流在运行结束前意外中断",
      );
    }
    try {
      await reader.cancel();
    } catch {
      // Terminal delivery succeeded; cleanup failure must not replace it.
    }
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
