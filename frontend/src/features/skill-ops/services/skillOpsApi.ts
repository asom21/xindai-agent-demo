import {
  API_BASE_URL,
  ApiError,
  apiErrorFromResponse,
  responseMimeType,
} from "../../../api/http";
import { openRunEventStream } from "../../fetch-agent/services/fetchAgentApi";
import type { RunEvent } from "../../fetch-agent/types";
import type {
  OpsDebugRunRequest,
  OpsSkillCatalog,
  OpsSkillCreateRequest,
  OpsSkillDetail,
  OpsSkillItem,
  OpsSkillSaveRequest,
} from "../types";

const HASH_PATTERN = /^[0-9a-f]{64}$/;
const STABLE_ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isSkillItem = (value: unknown): value is OpsSkillItem =>
  isRecord(value) &&
  typeof value.id === "string" && STABLE_ID_PATTERN.test(value.id) &&
  typeof value.description === "string" && value.description.trim().length > 0 &&
  typeof value.content_hash === "string" && HASH_PATTERN.test(value.content_hash) &&
  typeof value.builtin === "boolean" &&
  (value.role === "intent" || value.role === "business") &&
  typeof value.enabled === "boolean";

const isSkillDetail = (value: unknown): value is OpsSkillDetail =>
  isRecord(value) &&
  typeof value.body === "string" && value.body.trim().length > 0 &&
  isSkillItem(value);

const invalidResponse = (status: number): never => {
  throw new ApiError("invalid_response", "服务响应格式无效", status);
};

const requestJson = async (
  path: string,
  options: RequestInit = {},
): Promise<{ payload: unknown; status: number }> => {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    throw await apiErrorFromResponse(response);
  }
  if (response.status === 204) {
    return { payload: null, status: response.status };
  }
  if (responseMimeType(response) !== "application/json") {
    return invalidResponse(response.status);
  }
  try {
    return { payload: await response.json(), status: response.status };
  } catch {
    return invalidResponse(response.status);
  }
};

export const fetchOpsSkillCatalog = async (signal?: AbortSignal): Promise<OpsSkillCatalog> => {
  const { payload, status } = await requestJson("/ops/fetch-skills", { signal });
  if (!isRecord(payload) || typeof payload.intent_skill_id !== "string" ||
      !STABLE_ID_PATTERN.test(payload.intent_skill_id) || !Array.isArray(payload.items) ||
      !payload.items.every(isSkillItem)) {
    return invalidResponse(status);
  }
  return payload as unknown as OpsSkillCatalog;
};

export const fetchOpsSkill = async (
  skillId: string,
  signal?: AbortSignal,
): Promise<OpsSkillDetail> => {
  const { payload, status } = await requestJson(
    `/ops/fetch-skills/${encodeURIComponent(skillId)}`,
    { signal },
  );
  return isSkillDetail(payload) ? payload : invalidResponse(status);
};

export const createFetchSkill = async (
  request: OpsSkillCreateRequest,
): Promise<OpsSkillDetail> => {
  const { payload, status } = await requestJson("/ops/fetch-skills", {
    method: "POST",
    body: JSON.stringify(request),
  });
  return isSkillDetail(payload) ? payload : invalidResponse(status);
};

export const saveFetchSkill = async (
  skillId: string,
  request: OpsSkillSaveRequest,
): Promise<OpsSkillDetail> => {
  const { payload, status } = await requestJson(
    `/ops/fetch-skills/${encodeURIComponent(skillId)}/save`,
    { method: "POST", body: JSON.stringify(request) },
  );
  return isSkillDetail(payload) ? payload : invalidResponse(status);
};

export const deleteFetchSkill = async (skillId: string, expectedHash: string): Promise<void> => {
  await requestJson(`/ops/fetch-skills/${encodeURIComponent(skillId)}/delete`, {
    method: "POST",
    body: JSON.stringify({ expected_hash: expectedHash }),
  });
};

export const restoreBuiltinSkill = async (
  skillId: string,
  expectedHash: string,
): Promise<OpsSkillDetail> => {
  const { payload, status } = await requestJson(
    `/ops/fetch-skills/${encodeURIComponent(skillId)}/restore-builtin`,
    { method: "POST", body: JSON.stringify({ expected_hash: expectedHash }) },
  );
  return isSkillDetail(payload) ? payload : invalidResponse(status);
};

export const openFetchDebugRun = async (
  request: OpsDebugRunRequest,
  onEvent: (event: RunEvent) => void,
  signal?: AbortSignal,
): Promise<void> => openRunEventStream("/ops/fetch-debug/runs", request, onEvent, signal);
