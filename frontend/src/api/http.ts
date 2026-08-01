import type { PublicError } from "../features/fetch-agent/types";

const PUBLIC_ERROR_KEYS = new Set(["code", "message", "stage"]);
const RUN_STAGES = new Set([
  "run",
  "intent",
  "router",
  "extraction",
  "validation",
]);

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "/api"
).replace(/\/$/, "");

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly stage?: PublicError["stage"];

  constructor(
    code: string,
    message: string,
    status: number,
    stage?: PublicError["stage"],
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.stage = stage;
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isAbortError = (value: unknown): boolean =>
  (value instanceof DOMException && value.name === "AbortError") ||
  (isRecord(value) && value.name === "AbortError");

export const responseMimeType = (response: Response): string =>
  (response.headers.get("Content-Type") ?? "")
    .split(";", 1)[0]
    .trim()
    .toLowerCase();

export const cancelResponseBody = async (response: Response): Promise<void> => {
  try {
    await response.body?.cancel();
  } catch {
    // Body cleanup is best-effort and must not replace the public error.
  }
};

const parsePublicError = (value: unknown): PublicError | null => {
  if (
    !isRecord(value) ||
    Object.keys(value).some((key) => !PUBLIC_ERROR_KEYS.has(key))
  ) {
    return null;
  }
  if (
    typeof value.code !== "string" ||
    !/^[a-z][a-z0-9_]*$/.test(value.code) ||
    typeof value.message !== "string" ||
    value.message.length === 0
  ) {
    return null;
  }
  if (
    value.stage !== undefined &&
    value.stage !== null &&
    (typeof value.stage !== "string" || !RUN_STAGES.has(value.stage))
  ) {
    return null;
  }
  return {
    code: value.code,
    message: value.message,
    stage: value.stage as PublicError["stage"],
  };
};

export const apiErrorFromResponse = async (
  response: Response,
): Promise<ApiError> => {
  if (responseMimeType(response) === "application/json") {
    try {
      const payload: unknown = await response.json();
      const publicError = isRecord(payload)
        ? parsePublicError(payload.error)
        : null;
      if (publicError) {
        return new ApiError(
          publicError.code,
          publicError.message,
          response.status,
          publicError.stage,
        );
      }
    } catch (error) {
      if (isAbortError(error)) {
        throw error;
      }
      // Fall through to a stable error without retaining the response body.
    }
  } else {
    await cancelResponseBody(response);
  }
  return new ApiError("http_error", "请求失败", response.status);
};
