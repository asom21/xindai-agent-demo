import {
  API_BASE_URL,
  ApiError,
  apiErrorFromResponse,
  cancelResponseBody,
  responseMimeType,
} from "../../../api/http";
import type {
  DocumentPayload,
  FetchRunRequest,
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
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ISO_TIMESTAMP_PATTERN =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/;
const MODEL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:/-]*$/;
const SKILL_CAPABILITY_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const PUBLIC_ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]*$/;
const AMOUNT_FIELD_ID_PATTERN = /^[A-Za-z][A-Za-z0-9_]*$/;
const ROW_NUMBER_PATTERN = /^(|[0-9]{4,})$/;
const FINITE_DECIMAL_PATTERN =
  /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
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
]);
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
  "validation",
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
  const codePointLength = Array.from(value).length;
  return (
    codePointLength >= minLength &&
    codePointLength <= maxLength &&
    (pattern === undefined || pattern.test(value))
  );
};

const isFiniteJsonValue = (
  value: unknown,
  ancestors = new WeakSet<object>(),
): boolean => {
  if (
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean"
  ) {
    return true;
  }
  if (typeof value === "number") {
    return Number.isFinite(value);
  }
  if (typeof value !== "object") {
    return false;
  }
  let added = false;
  try {
    if (ancestors.has(value)) {
      return false;
    }
    ancestors.add(value);
    added = true;

    if (Array.isArray(value)) {
      if (Object.getPrototypeOf(value) !== Array.prototype) {
        return false;
      }
      const keys = Reflect.ownKeys(value);
      if (keys.length !== value.length + 1 || !keys.includes("length")) {
        return false;
      }
      for (let index = 0; index < value.length; index += 1) {
        const descriptor = Object.getOwnPropertyDescriptor(value, String(index));
        if (
          !descriptor ||
          descriptor.enumerable !== true ||
          !("value" in descriptor) ||
          !isFiniteJsonValue(descriptor.value, ancestors)
        ) {
          return false;
        }
      }
      return true;
    }

    if (Object.getPrototypeOf(value) !== Object.prototype) {
      return false;
    }
    for (const key of Reflect.ownKeys(value)) {
      if (typeof key !== "string") {
        return false;
      }
      const descriptor = Object.getOwnPropertyDescriptor(value, key);
      if (
        !descriptor ||
        descriptor.enumerable !== true ||
        !("value" in descriptor) ||
        !isFiniteJsonValue(descriptor.value, ancestors)
      ) {
        return false;
      }
    }
    return true;
  } catch {
    return false;
  } finally {
    if (added) {
      ancestors.delete(value);
    }
  }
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
  value.storage === "memory";

const isUuid = (value: unknown): value is string =>
  typeof value === "string" && UUID_PATTERN.test(value);

const isFiniteDecimalString = (value: unknown): value is string =>
  typeof value === "string" && FINITE_DECIMAL_PATTERN.test(value);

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
  isBoundedString(value.name, 1, 200) &&
  isConfidence(value.confidence) &&
  (value.value === undefined || value.value === null || typeof value.value === "string") &&
  (value.bbox === undefined || value.bbox === null || isBoundingBox(value.bbox));

const isAmountField = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(value, AMOUNT_FIELD_KEYS) &&
  isPatternString(value.field_id, AMOUNT_FIELD_ID_PATTERN) &&
  isBoundedString(value.label, 1, 200) &&
  typeof value.row_no === "string" &&
  ROW_NUMBER_PATTERN.test(value.row_no) &&
  typeof value.section === "string" &&
  STATEMENT_SECTIONS.has(value.section) &&
  typeof value.calculation_role === "string" &&
  CALCULATION_ROLES.has(value.calculation_role) &&
  (value.sign === -1 || value.sign === 1) &&
  (value.value === undefined ||
    value.value === null ||
    isFiniteDecimalString(value.value)) &&
  isConfidence(value.confidence) &&
  (value.bbox === undefined || value.bbox === null || isBoundingBox(value.bbox));

const isStatementPeriod = (value: unknown): boolean => {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, new Set(["report_year", "report_date", "fields"])) ||
    typeof value.report_year !== "string" ||
    !/^[0-9]{4}$/.test(value.report_year) ||
    (value.report_date !== undefined &&
      value.report_date !== null &&
      typeof value.report_date !== "string") ||
    !Array.isArray(value.fields) ||
    !value.fields.every(isAmountField)
  ) {
    return false;
  }
  const fieldIds = value.fields.map((field) => field.field_id);
  return new Set(fieldIds).size === fieldIds.length;
};

const isValidationCheck = (value: unknown): boolean =>
  isRecord(value) &&
  hasOnlyKeys(
    value,
    new Set(["name", "status", "expected", "actual", "difference", "missing_fields"]),
  ) &&
  isBoundedString(value.name, 1, 200) &&
  (value.status === "passed" ||
    value.status === "failed" ||
    value.status === "skipped") &&
  (value.expected === undefined ||
    value.expected === null ||
    isFiniteDecimalString(value.expected)) &&
  (value.actual === undefined ||
    value.actual === null ||
    isFiniteDecimalString(value.actual)) &&
  (value.difference === undefined ||
    value.difference === null ||
    isFiniteDecimalString(value.difference)) &&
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
  isBoundedString(value.reason_summary, 1, 300) &&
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
    event.data?.trace_available === true &&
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
    typeof event.data?.trace_available === "boolean" &&
    event.error != null,
};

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
  return true;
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
    (value.validation !== null && !isValidationSummary(value.validation)) ||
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
  if (!EVENT_CONTRACT_GUARDS[event.event_type](event)) {
    return invalidRunEvent();
  }
  return event;
};

export const fetchBalanceSheetExample = async (
  signal?: AbortSignal,
): Promise<DocumentPayload> => {
  const { payload, status } = await fetchJson(
    "/examples/fetch/balance-sheet",
    signal,
  );
  if (
    (!Array.isArray(payload) && !isRecord(payload)) ||
    !isFiniteJsonValue(payload)
  ) {
    return invalidResponse(status);
  }
  return payload as DocumentPayload;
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
