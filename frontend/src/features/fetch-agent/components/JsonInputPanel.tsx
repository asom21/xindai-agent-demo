import { useEffect, useMemo, useRef, useState } from "react";

import { fetchBalanceSheetExample } from "../services/fetchAgentApi";

interface JsonInputPanelProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

interface JsonValidity {
  valid: boolean;
  parsed?: object;
  message: string;
}

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

const safeParseMessage = (error: unknown): string => {
  if (!(error instanceof SyntaxError)) {
    return "无法解析当前 JSON";
  }
  const sanitized = error.message
    .replace(/"[^"\r\n]*"/g, '"…"')
    .replace(/'[^'\r\n]*'/g, "'…'")
    .replace(/\s+/g, " ")
    .trim();
  return sanitized.slice(0, 88) || "无法解析当前 JSON";
};

const inspectJson = (value: string): JsonValidity => {
  try {
    const parsed: unknown = JSON.parse(value);
    if (typeof parsed !== "object" || parsed === null) {
      return { valid: false, message: "JSON 顶层必须是对象或数组" };
    }
    const count = Array.isArray(parsed) ? parsed.length : 1;
    return { valid: true, parsed, message: `${count} 个数据块` };
  } catch (error) {
    return { valid: false, message: safeParseMessage(error) };
  }
};

export const JsonInputPanel = ({
  value,
  onChange,
  disabled = false,
}: JsonInputPanelProps) => {
  const initialValue = useRef(value);
  const lastLoadedValue = useRef<string | null>(null);
  const activeRequest = useRef<{ id: number; controller: AbortController } | null>(null);
  const requestId = useRef(0);
  const disabledRef = useRef(disabled);
  disabledRef.current = disabled;
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const validity = useMemo(() => inspectJson(value), [value]);

  useEffect(
    () => () => {
      requestId.current += 1;
      const request = activeRequest.current;
      activeRequest.current = null;
      request?.controller.abort();
    },
    [],
  );

  useEffect(() => {
    if (!disabled || !activeRequest.current) {
      return;
    }
    requestId.current += 1;
    const request = activeRequest.current;
    activeRequest.current = null;
    request.controller.abort();
    setLoading(false);
  }, [disabled]);

  const load = async () => {
    activeRequest.current?.controller.abort();
    const controller = new AbortController();
    const id = ++requestId.current;
    activeRequest.current = { id, controller };
    setLoading(true);
    setLoadFailed(false);
    try {
      const payload = await fetchBalanceSheetExample(controller.signal);
      if (
        disabledRef.current ||
        controller.signal.aborted ||
        activeRequest.current?.id !== id
      ) {
        return;
      }
      const formatted = JSON.stringify(payload, null, 2);
      lastLoadedValue.current = formatted;
      onChange(formatted);
    } catch (error) {
      if (
        !controller.signal.aborted &&
        activeRequest.current?.id === id &&
        !isAbortError(error)
      ) {
        setLoadFailed(true);
      }
    } finally {
      if (activeRequest.current?.id === id) {
        activeRequest.current = null;
        setLoading(false);
      }
    }
  };

  const format = () => {
    if (validity.valid) {
      onChange(JSON.stringify(validity.parsed, null, 2));
    }
  };

  return (
    <section className="json-panel" aria-labelledby="json-panel-title">
      <div className="fetch-section-heading">
        <div>
          <p className="fetch-section-heading__eyebrow">输入材料</p>
          <h2 id="json-panel-title">测试 JSON</h2>
        </div>
        <button
          type="button"
          aria-label="载入测试数据"
          onClick={() => void load()}
          disabled={disabled}
        >
          {loading ? "正在载入…" : "载入测试数据"}
        </button>
      </div>

      <label className="json-panel__label" htmlFor="fetch-json-input">
        测试 JSON
      </label>
      <textarea
        id="fetch-json-input"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        spellCheck={false}
        rows={18}
      />

      <div className="json-panel__footer">
        <p
          className={`json-panel__validity${validity.valid ? "" : " json-panel__validity--error"}`}
          data-testid="json-validity"
          data-valid={String(validity.valid)}
          role={validity.valid ? "status" : "alert"}
        >
          {validity.valid ? `JSON 格式正确 · ${validity.message}` : `JSON 格式错误 · ${validity.message}`}
        </p>
        <div className="json-panel__actions">
          <button type="button" onClick={format} disabled={disabled || !validity.valid}>
            格式化
          </button>
          <button
            type="button"
            onClick={() => onChange(lastLoadedValue.current ?? initialValue.current)}
            disabled={disabled}
          >
            重置
          </button>
        </div>
      </div>
      {loadFailed && (
        <p className="fetch-inline-error" role="alert">
          测试数据载入失败，请稍后重试。
        </p>
      )}
    </section>
  );
};
