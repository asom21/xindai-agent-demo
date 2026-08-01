export type JsonPrimitive = string | number | boolean | null;
export type JsonValue = JsonPrimitive | JsonObject | JsonValue[];
export type JsonObject = { [key: string]: JsonValue };
export type DocumentPayload = JsonObject | JsonValue[];

export type ThinkingLevel = "off" | "low" | "medium" | "high";
export type EffectiveThinking = "provider_default" | ThinkingLevel;

export type AgentId = "fetch" | "analysis" | "report";
export type AgentStatus = "available" | "coming_soon";

export interface AgentDescriptor {
  id: AgentId;
  name: string;
  status: AgentStatus;
  route: string | null;
}

export interface AgentCatalogResponse {
  model: string;
  items: AgentDescriptor[];
}

export type MaterialType =
  | "Valueadded_invoice"
  | "Common_invoice"
  | "Quota_invoice"
  | "Taxi_invoice"
  | "Train_ticket"
  | "ID_Card"
  | "Business_License"
  | "Balance_Sheet"
  | "Cash_Flow_Statement"
  | "Income_Statement"
  | "Bank_Statement"
  | "Alipay_Statement"
  | "WeChatPay_Statement"
  | "other";

export type OtherTag =
  | "主体与股权信息"
  | "治理与人员信息"
  | "经营与产品信息"
  | "合作与资信信息"
  | "财务信息";

export type SkillRole = "intent" | "business";

export interface SkillMetadata {
  id: string;
  description: string;
  enabled: true;
  content_hash: string;
  role: SkillRole;
  material_types: MaterialType[];
}

export interface SkillCatalogResponse {
  items: SkillMetadata[];
}

export interface HealthStatus {
  status: "ok";
  model_configured: boolean;
  model: string;
  skill_count: number;
  storage: "memory";
}

export interface FetchRunRequest {
  conversation_id?: string | null;
  message: string;
  document_payload: DocumentPayload;
  thinking_level: ThinkingLevel;
}

export type BoundingBox = [number, number, number, number];

export interface SourceField {
  name: string;
  value?: string | null;
  confidence: number;
  bbox?: BoundingBox | null;
}

export type StatementSection =
  | "current_assets"
  | "noncurrent_assets"
  | "current_liabilities"
  | "noncurrent_liabilities"
  | "equity"
  | "balance_sheet_reconciliation"
  | "operating_cash_flow"
  | "investing_cash_flow"
  | "financing_cash_flow"
  | "cash_reconciliation"
  | "income_statement"
  | "other";

export type CalculationRole =
  | "header"
  | "component"
  | "subtotal"
  | "total"
  | "memo";

export interface AmountField {
  field_id: string;
  label: string;
  row_no: string;
  section: StatementSection;
  calculation_role: CalculationRole;
  sign: -1 | 1;
  value?: string | null;
  confidence: number;
  bbox?: BoundingBox | null;
}

export interface StatementPeriod {
  report_year: string;
  report_date?: string | null;
  fields: AmountField[];
}

export type ValidationCheckStatus = "passed" | "failed" | "skipped";

export interface ValidationCheck {
  name: string;
  status: ValidationCheckStatus;
  expected?: string | null;
  actual?: string | null;
  difference?: string | null;
  missing_fields: string[];
}

export interface ValidationSummary {
  status: "passed" | "failed" | "partial";
  checks: ValidationCheck[];
  missing_fields: string[];
}

export interface FinancialStatementResult {
  result_kind: "financial_statement";
  status: "success" | "validation_warning";
  document_type: "Balance_Sheet" | "Cash_Flow_Statement" | "Income_Statement";
  report_info: SourceField[];
  periods: StatementPeriod[];
  confidence_score: number;
  validation?: ValidationSummary | null;
  error_message?: string | null;
}

export interface TransactionRow {
  row_index: number;
  cells: SourceField[];
}

export interface AccountStatementResult {
  result_kind: "account_statement";
  status: "success" | "validation_warning";
  document_type: "Bank_Statement" | "Alipay_Statement" | "WeChatPay_Statement";
  metadata: SourceField[];
  columns: string[];
  transactions: TransactionRow[];
  confidence_score: number;
  validation?: ValidationSummary | null;
  error_message?: string | null;
}

export interface ExtractedSection {
  title: string;
  content: string;
  confidence: number;
  page_indexes: number[];
}

export interface OtherMaterialResult {
  result_kind: "other_material";
  status: "success" | "validation_warning";
  document_type: "other";
  tags: OtherTag[];
  summary: string;
  sections: ExtractedSection[];
  validation?: ValidationSummary | null;
  error_message?: string | null;
}

export type FetchBusinessResult =
  | FinancialStatementResult
  | AccountStatementResult
  | OtherMaterialResult;

export interface IntentResult {
  document_type: MaterialType;
  tags: OtherTag[];
  confidence: number;
  reason_summary: string;
}

export interface UsageSnapshot {
  requests: number;
  tool_calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  total_tokens: number;
}

export type RunEventType =
  | "run.started"
  | "stage.started"
  | "intent.completed"
  | "skill.selected"
  | "capability.loaded"
  | "model.request.completed"
  | "validation.completed"
  | "stage.completed"
  | "run.completed"
  | "run.failed";

export type RunStatus = "pending" | "running" | "completed" | "failed" | "cancelled";
export type RunStageName = "run" | "intent" | "router" | "extraction" | "validation";
export type RunEventStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled"
  | "skipped";
export type StageName = "intent" | "extraction";
export type StageStatus = "pending" | "running" | "completed" | "failed" | "cancelled";

export interface PublicError {
  code: string;
  message: string;
  stage?: RunStageName | null;
}

export interface PublicEventData {
  trace_available?: boolean | null;
  conversation_id?: string | null;
  model?: string | null;
  requested_thinking?: ThinkingLevel | null;
  effective_thinking?: EffectiveThinking | null;
  intent?: IntentResult | null;
  skill_id?: string | null;
  capability_id?: string | null;
  model_request_count?: number | null;
  run_count?: number | null;
  duration_ms?: number | null;
  validation?: ValidationSummary | null;
  result?: FetchBusinessResult | null;
}

export interface RunEvent {
  event_id: string;
  run_id: string;
  timestamp: string;
  event_type: RunEventType;
  stage: RunStageName;
  status: RunEventStatus;
  message: string;
  usage_delta?: UsageSnapshot | null;
  error?: PublicError | null;
  data?: PublicEventData | null;
}

export interface StageSnapshot {
  name: StageName;
  status: StageStatus;
  duration_ms: number | null;
  usage: UsageSnapshot;
}

export interface RunRecordResponse {
  run_id: string;
  conversation_id: string;
  status: RunStatus;
  started_at: string;
  duration_ms: number | null;
  requested_thinking: ThinkingLevel;
  effective_thinking: EffectiveThinking | null;
  model_name: string;
  intent: IntentResult | null;
  selected_skill_id: string | null;
  intent_stage: StageSnapshot | null;
  extraction_stage: StageSnapshot | null;
  events: RunEvent[];
  usage: UsageSnapshot;
  validation: ValidationSummary | null;
  trace_id: string | null;
  span_id: string | null;
  logfire_url: string | null;
  error: PublicError | null;
}
