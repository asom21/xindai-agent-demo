import type { SkillRole, ThinkingLevel } from "../fetch-agent/types";

export interface OpsSkillItem {
  id: string;
  description: string;
  content_hash: string;
  builtin: boolean;
  role: SkillRole;
  enabled: boolean;
}

export interface OpsSkillDetail extends OpsSkillItem {
  body: string;
}

export interface OpsSkillCatalog {
  intent_skill_id: string;
  items: OpsSkillItem[];
}

export interface OpsSkillCreateRequest {
  skill_id: string;
  description: string;
  body: string;
  enabled: boolean;
}

export interface OpsSkillSaveRequest {
  description: string;
  body: string;
  enabled: boolean;
  expected_hash: string;
}

export interface OpsDebugRunRequest {
  message: string;
  thinking_level: ThinkingLevel;
  skill_override: {
    skill_id: string;
    description: string;
    body: string;
    enabled: boolean;
  } | null;
}
