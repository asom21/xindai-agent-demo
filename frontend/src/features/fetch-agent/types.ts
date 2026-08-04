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

export type MaterialType = string;

export type SkillRole = "intent" | "business";

export interface SkillMetadata {
  id: string;
  description: string;
  enabled: boolean;
  content_hash: string;
  role: SkillRole;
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
  thinking_level: ThinkingLevel;
}

export type ResultFormat = "text";
export type FetchBusinessResult = string;
export type FetchResult = FetchBusinessResult;

export interface IntentResult {
  document_type: MaterialType;
  tag: string;
}

export interface RouteDecision {
  decision: "route";
  intent: IntentResult;
}

export type FetchDecision = RouteDecision;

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
  | "decision.completed"
  | "skill.selected"
  | "capability.loaded"
  | "model.request.completed"
  | "stage.completed"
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

export interface PublicWarning {
  code: string;
  message: string;
  stage: RunStageName;
}

export interface PublicEventData {
  trace_available?: boolean | null;
  conversation_id?: string | null;
  model?: string | null;
  requested_thinking?: ThinkingLevel | null;
  effective_thinking?: EffectiveThinking | null;
  intent?: IntentResult | null;
  decision?: FetchDecision | null;
  skill_id?: string | null;
  capability_id?: string | null;
  model_request_count?: number | null;
  run_count?: number | null;
  duration_ms?: number | null;
  result_format?: ResultFormat | null;
  result?: FetchResult | null;
  warnings?: PublicWarning[] | null;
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
  decision: FetchDecision | null;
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
