import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../../../api/http";
import {
  fetchRunTrace,
  openFetchRun,
} from "../services/fetchAgentApi";
import {
  orderedUniqueEvents,
  selectAuthoritativeTerminal,
} from "../services/runRecord";
import {
  consumeRunEvent,
  initialRunState,
  type FetchRunState,
  type FetchRunUiStatus,
} from "../services/streamProtocol";
import type {
  DirectAnswerResult,
  FetchResult,
  PublicError,
  ResultFormat,
  RunEvent,
  StreamingHealthStatus,
  ThinkingLevel,
} from "../types";

export type FetchRunStatus = FetchRunUiStatus | "cancelled";
export type FetchConnectionStatus = "healthy" | "checking";

export interface FetchChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  format?: ResultFormat;
}

interface UseFetchRunState extends Omit<FetchRunState, "status"> {
  status: FetchRunStatus;
  messages: FetchChatMessage[];
  hasEvents: boolean;
  connectionStatus: FetchConnectionStatus;
}

export interface StartFetchRunInput {
  message: string;
  documentText?: string | null;
  thinkingLevel: ThinkingLevel;
}

interface ActiveFetchRequest {
  id: number;
  streamController: AbortController;
  recoveryController: AbortController;
  runState: FetchRunState;
  startedAtMs: number;
  staleTimer?: ReturnType<typeof setTimeout>;
  elapsedTimer?: ReturnType<typeof setInterval>;
  staleTriggered: boolean;
  recovering: boolean;
  cancelledByUser: boolean;
}

const STREAM_INTERRUPTED_ERROR: PublicError = {
  code: "stream_interrupted",
  message: "运行连接已中断，暂时无法确认最终状态",
  stage: "run",
};

const isDirectAnswerResult = (
  result: FetchResult,
): result is DirectAnswerResult =>
  typeof result === "object" &&
  result !== null &&
  "result_type" in result;

const resultMessageContent = (result: FetchResult): string => {
  if (isDirectAnswerResult(result)) {
    return result.answer;
  }
  return typeof result === "string" ? result : JSON.stringify(result, null, 2);
};

const initialState = (): UseFetchRunState => ({
  ...initialRunState(),
  messages: [],
  hasEvents: false,
  connectionStatus: "healthy",
});

const isAbortError = (error: unknown): boolean =>
  (error instanceof DOMException && error.name === "AbortError") ||
  (typeof error === "object" &&
    error !== null &&
    "name" in error &&
    error.name === "AbortError");

const isTerminalStatus = (status: FetchRunUiStatus): boolean =>
  status === "success" || status === "failed" || status === "cancelled";

const clearRequestTimers = (request: ActiveFetchRequest): void => {
  if (request.staleTimer !== undefined) {
    clearTimeout(request.staleTimer);
    request.staleTimer = undefined;
  }
  if (request.elapsedTimer !== undefined) {
    clearInterval(request.elapsedTimer);
    request.elapsedTimer = undefined;
  }
};

const waitForPoll = (
  delayMs: number,
  signal: AbortSignal,
): Promise<boolean> => new Promise((resolve) => {
  if (signal.aborted) {
    resolve(false);
    return;
  }
  const timer = setTimeout(() => {
    signal.removeEventListener("abort", onAbort);
    resolve(true);
  }, delayMs);
  const onAbort = () => {
    clearTimeout(timer);
    resolve(false);
  };
  signal.addEventListener("abort", onAbort, { once: true });
});

export const useFetchRun = (streaming?: StreamingHealthStatus) => {
  const [state, setState] = useState<UseFetchRunState>(initialState);
  const mounted = useRef(true);
  const requestSequence = useRef(0);
  const messageSequence = useRef(0);
  const conversationId = useRef<string | undefined>(undefined);
  const activeRequest = useRef<ActiveFetchRequest | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      requestSequence.current += 1;
      const request = activeRequest.current;
      activeRequest.current = null;
      if (request) {
        clearRequestTimers(request);
        request.streamController.abort();
        request.recoveryController.abort();
      }
    };
  }, []);

  const start = useCallback(async ({
    message,
    documentText,
    thinkingLevel,
  }: StartFetchRunInput): Promise<boolean> => {
    if (activeRequest.current || message.trim().length === 0) {
      return false;
    }

    const requestId = ++requestSequence.current;
    const request: ActiveFetchRequest = {
      id: requestId,
      streamController: new AbortController(),
      recoveryController: new AbortController(),
      runState: initialRunState(),
      startedAtMs: Date.now(),
      staleTriggered: false,
      recovering: false,
      cancelledByUser: false,
    };
    activeRequest.current = request;

    const userMessage: FetchChatMessage = {
      id: `message-${++messageSequence.current}`,
      role: "user",
      content: message,
    };
    setState((current) => ({
      ...initialRunState(),
      status: "running",
      conversationId: conversationId.current,
      messages: [...current.messages, userMessage],
      hasEvents: false,
      connectionStatus: "healthy",
    }));

    const isCurrentRequest = (): boolean =>
      mounted.current && activeRequest.current?.id === requestId;

    const updateElapsed = (): void => {
      if (!isCurrentRequest() || isTerminalStatus(request.runState.status)) {
        return;
      }
      const durationMs = Math.max(Date.now() - request.startedAtMs, 0);
      request.runState = {
        ...request.runState,
        metrics: { ...request.runState.metrics, durationMs },
      };
      setState((current) =>
        current.status === "running"
          ? {
              ...current,
              metrics: { ...current.metrics, durationMs },
            }
          : current,
      );
    };

    const startElapsedTimer = (): void => {
      if (!streaming || request.elapsedTimer !== undefined) {
        return;
      }
      updateElapsed();
      request.elapsedTimer = setInterval(
        updateElapsed,
        Math.min(1_000, streaming.heartbeat_interval_ms),
      );
    };

    const scheduleStaleCheck = (): void => {
      if (!streaming || request.recovering || !isCurrentRequest()) {
        return;
      }
      if (request.staleTimer !== undefined) {
        clearTimeout(request.staleTimer);
      }
      request.staleTimer = setTimeout(() => {
        if (!isCurrentRequest() || request.cancelledByUser) {
          return;
        }
        request.staleTriggered = true;
        request.recovering = true;
        if (request.elapsedTimer !== undefined) {
          clearInterval(request.elapsedTimer);
          request.elapsedTimer = undefined;
        }
        setState((current) =>
          current.status === "running"
            ? { ...current, connectionStatus: "checking" }
            : current,
        );
        request.streamController.abort();
      }, streaming.stale_after_ms);
    };

    const recordActivity = (): void => {
      if (!isCurrentRequest() || request.recovering) {
        return;
      }
      setState((current) =>
        current.status === "running" && current.connectionStatus !== "healthy"
          ? { ...current, connectionStatus: "healthy" }
          : current,
      );
      scheduleStaleCheck();
    };

    const onEvent = (event: RunEvent): void => {
      if (
        !isCurrentRequest() ||
        request.cancelledByUser ||
        (request.streamController.signal.aborted && !request.recovering)
      ) {
        return;
      }
      recordActivity();
      let reduced = consumeRunEvent(request.runState, event);
      if (reduced === request.runState) {
        return;
      }
      if (reduced.status === "running") {
        reduced = {
          ...reduced,
          metrics: {
            ...reduced.metrics,
            durationMs: Math.max(Date.now() - request.startedAtMs, 0),
          },
        };
      }
      request.runState = reduced;
      if (reduced.status === "running") {
        startElapsedTimer();
      } else {
        clearRequestTimers(request);
      }
      if (reduced.conversationId) {
        conversationId.current = reduced.conversationId;
      }
      const completedResult =
        event.event_type === "run.completed" &&
        reduced.status === "success" &&
        reduced.result !== undefined
          ? reduced.result
          : undefined;
      const assistantMessage: FetchChatMessage | undefined =
        completedResult && reduced.resultFormat
        ? {
            id: `message-${++messageSequence.current}`,
            role: "assistant",
            content: resultMessageContent(completedResult),
            format: reduced.resultFormat,
          }
        : undefined;
      const visibleRunState = completedResult
        ? { ...reduced, result: undefined, resultFormat: undefined }
        : reduced;
      setState((current) => {
        if (current.status === "cancelled") {
          return current;
        }
        return {
          ...visibleRunState,
          messages: assistantMessage
            ? [...current.messages, assistantMessage]
            : current.messages,
          hasEvents: true,
          connectionStatus: request.recovering ? "checking" : "healthy",
        };
      });
    };

    const recoverTerminal = async (): Promise<boolean> => {
      const runId = request.runState.runId;
      if (!streaming || !runId || !isCurrentRequest()) {
        return false;
      }
      request.recovering = true;
      if (request.staleTimer !== undefined) {
        clearTimeout(request.staleTimer);
        request.staleTimer = undefined;
      }
      setState((current) =>
        current.status === "running"
          ? { ...current, connectionStatus: "checking" }
          : current,
      );

      const deadline = Date.now() + streaming.stale_after_ms;
      while (isCurrentRequest() && !request.cancelledByUser) {
        try {
          const record = await fetchRunTrace(
            runId,
            request.recoveryController.signal,
          );
          if (record.status !== "pending" && record.status !== "running") {
            const terminal = selectAuthoritativeTerminal(
              orderedUniqueEvents(record.events),
              record.status,
            );
            if (terminal) {
              onEvent(terminal);
              return isTerminalStatus(request.runState.status);
            }
          }
        } catch (error) {
          if (isAbortError(error) || request.recoveryController.signal.aborted) {
            return false;
          }
        }

        const remainingMs = deadline - Date.now();
        if (remainingMs <= 0) {
          return false;
        }
        const continued = await waitForPoll(
          Math.min(streaming.heartbeat_interval_ms, remainingMs),
          request.recoveryController.signal,
        );
        if (!continued) {
          return false;
        }
      }
      return false;
    };

    const failWith = (publicError: PublicError): void => {
      setState((current) =>
        current.status === "success" ||
        current.status === "failed" ||
        current.status === "cancelled"
          ? current
          : {
              ...current,
              status: "failed",
              error: publicError,
              connectionStatus: request.recovering ? "checking" : "healthy",
            },
      );
    };

    let streamError: unknown;
    scheduleStaleCheck();
    try {
      await openFetchRun(
        {
          ...(conversationId.current
            ? { conversation_id: conversationId.current }
            : {}),
          message,
          document_text:
            typeof documentText === "string" && documentText.trim().length > 0
              ? documentText
              : null,
          thinking_level: thinkingLevel,
        },
        onEvent,
        request.streamController.signal,
        { onActivity: recordActivity },
      );
    } catch (error) {
      streamError = error;
    }

    try {
      if (!isCurrentRequest() || request.cancelledByUser) {
        return false;
      }
      if (isTerminalStatus(request.runState.status)) {
        return true;
      }

      const recovered = await recoverTerminal();
      if (recovered) {
        return true;
      }
      if (!isCurrentRequest() || request.cancelledByUser) {
        return false;
      }

      if (
        request.staleTriggered ||
        (streaming !== undefined && request.runState.status === "running") ||
        streamError === undefined
      ) {
        clearRequestTimers(request);
        failWith(STREAM_INTERRUPTED_ERROR);
        return request.runState.events.length > 0;
      }
      if (request.streamController.signal.aborted || isAbortError(streamError)) {
        return false;
      }

      const publicError: PublicError = streamError instanceof ApiError
        ? {
            code: streamError.code,
            message: streamError.message,
            ...(streamError.stage ? { stage: streamError.stage } : {}),
          }
        : {
            code: "run_request_failed",
            message: "运行失败，请稍后重试",
            stage: "run",
          };
      failWith(publicError);
      return false;
    } finally {
      if (activeRequest.current?.id === requestId) {
        clearRequestTimers(request);
        request.recoveryController.abort();
        activeRequest.current = null;
      }
    }
  }, [streaming]);

  const cancel = useCallback(() => {
    const request = activeRequest.current;
    if (!request) {
      return;
    }
    request.cancelledByUser = true;
    activeRequest.current = null;
    requestSequence.current += 1;
    clearRequestTimers(request);
    request.streamController.abort();
    request.recoveryController.abort();
    setState((current) => ({
      ...current,
      status: "cancelled",
      error: {
        code: "run_cancelled",
        message: "本次运行已取消",
        stage: "run",
      },
    }));
  }, []);

  return { ...state, start, cancel };
};
