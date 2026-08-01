import { useCallback, useEffect, useRef, useState } from "react";

import { openFetchRun } from "../services/fetchAgentApi";
import {
  consumeRunEvent,
  initialRunState,
  type FetchRunState,
  type FetchRunUiStatus,
} from "../services/streamProtocol";
import type {
  DocumentPayload,
  FetchBusinessResult,
  PublicError,
  ThinkingLevel,
} from "../types";

export type FetchRunStatus = FetchRunUiStatus | "cancelled";

export interface FetchChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  result?: FetchBusinessResult;
}

interface UseFetchRunState extends Omit<FetchRunState, "status"> {
  status: FetchRunStatus;
  messages: FetchChatMessage[];
  controller?: AbortController;
}

export interface StartFetchRunInput {
  message: string;
  documentText: string;
  thinkingLevel: ThinkingLevel;
}

const initialState = (): UseFetchRunState => ({
  ...initialRunState(),
  messages: [],
});

const isAbortError = (error: unknown): boolean =>
  (error instanceof DOMException && error.name === "AbortError") ||
  (typeof error === "object" &&
    error !== null &&
    "name" in error &&
    error.name === "AbortError");

const parseDocument = (documentText: string): DocumentPayload | null => {
  try {
    const parsed: unknown = JSON.parse(documentText);
    return typeof parsed === "object" && parsed !== null
      ? (parsed as DocumentPayload)
      : null;
  } catch {
    return null;
  }
};

export const useFetchRun = () => {
  const [state, setState] = useState<UseFetchRunState>(initialState);
  const mounted = useRef(true);
  const requestSequence = useRef(0);
  const messageSequence = useRef(0);
  const conversationId = useRef<string | undefined>(undefined);
  const activeRequest = useRef<{
    id: number;
    controller: AbortController;
    runState: FetchRunState;
  } | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      requestSequence.current += 1;
      const request = activeRequest.current;
      activeRequest.current = null;
      request?.controller.abort();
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
    const documentPayload = parseDocument(documentText);
    if (!documentPayload) {
      const error: PublicError = {
        code: "invalid_document_json",
        message: "测试 JSON 格式无效",
        stage: "run",
      };
      setState((current) => ({ ...current, error }));
      return false;
    }

    const controller = new AbortController();
    const requestId = ++requestSequence.current;
    activeRequest.current = {
      id: requestId,
      controller,
      runState: initialRunState(),
    };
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
      controller,
    }));

    const onEvent = (event: Parameters<typeof openFetchRun>[1] extends (value: infer T) => void ? T : never) => {
      if (
        !mounted.current ||
        controller.signal.aborted ||
        activeRequest.current?.id !== requestId
      ) {
        return;
      }
      const request = activeRequest.current;
      const reduced = consumeRunEvent(request.runState, event);
      if (reduced === request.runState) {
        return;
      }
      request.runState = reduced;
      if (reduced.conversationId) {
        conversationId.current = reduced.conversationId;
      }
      const terminal = event.event_type === "run.completed" || event.event_type === "run.failed";
      const completedNow =
        event.event_type === "run.completed" &&
        reduced.status === "success" &&
        reduced.result !== undefined;
      const assistantMessage: FetchChatMessage | undefined = completedNow
        ? {
            id: `message-${++messageSequence.current}`,
            role: "assistant",
            content: "取数完成",
            result: reduced.result,
          }
        : undefined;
      setState((current) => {
        if (current.status === "cancelled") {
          return current;
        }
        return {
          ...reduced,
          messages: assistantMessage
            ? [...current.messages, assistantMessage]
            : current.messages,
          controller: terminal ? undefined : current.controller,
        };
      });
    };

    try {
      await openFetchRun(
        {
          ...(conversationId.current
            ? { conversation_id: conversationId.current }
            : {}),
          message,
          document_payload: documentPayload,
          thinking_level: thinkingLevel,
        },
        onEvent,
        controller.signal,
      );
      return true;
    } catch (error) {
      if (
        !mounted.current ||
        activeRequest.current?.id !== requestId ||
        controller.signal.aborted ||
        isAbortError(error)
      ) {
        return false;
      }
      activeRequest.current = null;
      setState((current) =>
        current.status === "success" || current.status === "failed"
          ? { ...current, controller: undefined }
          : {
              ...current,
              status: "failed",
              controller: undefined,
              error: {
                code: "run_request_failed",
                message: "运行失败，请稍后重试",
                stage: "run",
              },
            },
      );
      return false;
    } finally {
      if (activeRequest.current?.id === requestId) {
        activeRequest.current = null;
        if (mounted.current) {
          setState((current) => ({ ...current, controller: undefined }));
        }
      }
    }
  }, []);

  const cancel = useCallback(() => {
    const request = activeRequest.current;
    if (!request) {
      return;
    }
    activeRequest.current = null;
    requestSequence.current += 1;
    request.controller.abort();
    setState((current) => ({
      ...current,
      status: "cancelled",
      controller: undefined,
      error: {
        code: "run_cancelled",
        message: "本次运行已取消",
        stage: "run",
      },
    }));
  }, []);

  return { ...state, start, cancel };
};
