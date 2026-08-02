export type ThinkingLevel = "off" | "low" | "high";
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

export interface StreamingHealthStatus {
  heartbeat_interval_ms: number;
  stale_after_ms: number;
}

export interface HealthStatus {
  status: "ok";
  model_configured: boolean;
  model: string;
  skill_count: number;
  storage: "memory";
  streaming: StreamingHealthStatus;
}

export interface FetchTestCaseMetadata {
  id: string;
  name: string;
  description: string;
  char_count: number;
}

export interface FetchTestCaseCatalog {
  items: FetchTestCaseMetadata[];
}

export interface FetchTestCaseContent {
  id: string;
  name: string;
  content: string;
}

export interface FetchRunRequest {
  conversation_id?: string | null;
  message: string;
  document_text?: string | null;
  thinking_level: ThinkingLevel;
}

export type ResultFormat = "json" | "markdown" | "text";
export type FetchBusinessResult = Record<string, unknown> | string;

export type DirectAnswerReason =
  | "chat"
  | "missing_document"
  | "out_of_scope"
  | "unsupported_material";

export interface DirectAnswerResult {
  result_type: "direct_answer";
  reason: DirectAnswerReason;
  answer: string;
  detected_document_type?: MaterialType | null;
}

export type FetchResult = FetchBusinessResult | DirectAnswerResult;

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
  | "direct_answer.completed"
  | "skill.selected"
  | "capability.loaded"
  | "model.request.completed"
  | "stage.completed"
  | "output.snapshot"
  | "output.delta"
  | "run.completed"
  | "run.failed";

export type RunStatus = "pending" | "running" | "completed" | "failed" | "cancelled";
export type RunStageName = "run" | "intent" | "router" | "extraction";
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
  result_format?: ResultFormat | null;
  result?: FetchResult | null;
  partial?: boolean | null;
  delta?: string | null;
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
  trace_id: string | null;
  span_id: string | null;
  logfire_url: string | null;
  error: PublicError | null;
}
