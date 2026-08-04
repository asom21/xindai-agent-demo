import { useEffect, useMemo, useRef, useState } from "react";
import { FileText, Search, X } from "lucide-react";

import { fetchTestCase } from "../services/fetchAgentApi";
import type { FetchTestCaseMetadata } from "../types";
import { countCodePoints } from "../utils/text";

export interface TestCaseDraft {
  caseId: string | null;
  name: string;
  text: string;
  originalText: string | null;
}

interface TestCaseDialogProps {
  open: boolean;
  running?: boolean;
  items: FetchTestCaseMetadata[];
  current: TestCaseDraft;
  composerText?: string;
  catalogError?: string;
  onCancel: () => void;
  onCaseLoaded?: () => void;
  onUse: (draft: TestCaseDraft) => void;
}

const CUSTOM_ID = "__custom__";

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

export const TestCaseDialog = ({
  open,
  running = false,
  items,
  current,
  composerText = "",
  catalogError,
  onCancel,
  onCaseLoaded,
  onUse,
}: TestCaseDialogProps) => {
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(current.caseId ?? CUSTOM_ID);
  const [selectedName, setSelectedName] = useState(current.name);
  const [text, setText] = useState(current.text);
  const [originalText, setOriginalText] = useState<string | null>(current.originalText);
  const [loadedCaseId, setLoadedCaseId] = useState<string | null>(
    current.caseId !== null && current.originalText !== null ? current.caseId : null,
  );
  const [loading, setLoading] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const requestRef = useRef<AbortController | null>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    if (!open) {
      requestRef.current?.abort();
      requestRef.current = null;
      return;
    }
    setQuery("");
    setSelectedId(current.caseId ?? CUSTOM_ID);
    setSelectedName(current.name);
    setText(current.text);
    setOriginalText(current.originalText);
    setLoadedCaseId(
      current.caseId !== null && current.originalText !== null ? current.caseId : null,
    );
    setLoading(false);
    setLoadFailed(false);
  }, [current, open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const previousFocus = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    const frame = window.requestAnimationFrame(() => {
      const firstFocusable = dialogRef.current?.querySelector<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      firstFocusable?.focus();
    });
    return () => {
      window.cancelAnimationFrame(frame);
      previousFocus?.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!running) {
      return;
    }
    requestRef.current?.abort();
    requestRef.current = null;
    setLoading(false);
  }, [running]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const request = requestRef.current;
      requestRef.current = null;
      request?.abort();
    };
  }, []);

  const filteredItems = useMemo(() => {
    const keyword = query.trim().toLocaleLowerCase();
    if (!keyword) {
      return items;
    }
    return items.filter((item) =>
      [item.name, item.id, item.description].some((value) =>
        value.toLocaleLowerCase().includes(keyword),
      ),
    );
  }, [items, query]);

  const loadSelectedCase = async (caseId: string) => {
    if (running) {
      return;
    }
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setSelectedId(caseId);
    setSelectedName(items.find((item) => item.id === caseId)?.name ?? caseId);
    setText("");
    setOriginalText(null);
    setLoadedCaseId(null);
    setLoading(true);
    setLoadFailed(false);
    try {
      const content = await fetchTestCase(caseId, controller.signal);
      if (
        !mountedRef.current ||
        controller.signal.aborted ||
        requestRef.current !== controller
      ) {
        return;
      }
      setSelectedName(content.name);
      setText(content.content);
      setOriginalText(content.content);
      setLoadedCaseId(content.id);
      onCaseLoaded?.();
    } catch (error) {
      if (
        mountedRef.current &&
        !controller.signal.aborted &&
        requestRef.current === controller &&
        !isAbortError(error)
      ) {
        setLoadFailed(true);
      }
    } finally {
      if (mountedRef.current && requestRef.current === controller) {
        requestRef.current = null;
        setLoading(false);
      }
    }
  };

  const chooseCustom = () => {
    if (running) {
      return;
    }
    requestRef.current?.abort();
    requestRef.current = null;
    setSelectedId(CUSTOM_ID);
    setSelectedName("自定义输入");
    setText("");
    setOriginalText(null);
    setLoadedCaseId(null);
    setLoading(false);
    setLoadFailed(false);
  };

  if (!open) {
    return null;
  }

  const custom = selectedId === CUSTOM_ID;
  const caseBodyReady = custom || loadedCaseId === selectedId;
  const canUse =
    !running &&
    !loading &&
    !loadFailed &&
    caseBodyReady &&
    (custom || text.trim().length > 0);
  const willOverwrite = composerText.trim().length > 0 && composerText !== text;

  const handleDialogKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
      return;
    }
    if (event.key !== "Tab") {
      return;
    }
    const focusable = Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ) ?? [],
    ).filter((element) => element.getAttribute("aria-hidden") !== "true");
    if (focusable.length === 0) {
      event.preventDefault();
      dialogRef.current?.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  return (
    <div className="test-case-dialog-overlay" role="presentation">
      <section
        ref={dialogRef}
        className="test-case-dialog"
        role="dialog"
        tabIndex={-1}
        aria-modal="true"
        aria-labelledby="test-case-dialog-title"
        onKeyDown={handleDialogKeyDown}
      >
        <header className="test-case-dialog__header">
          <div>
            <p>输入材料</p>
            <h2 id="test-case-dialog-title">选择测试案例</h2>
          </div>
          <button type="button" aria-label="关闭测试案例" onClick={onCancel}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div className="test-case-dialog__body">
          <aside className="test-case-dialog__catalog" aria-label="测试案例目录">
            <label className="test-case-dialog__search">
              <Search size={16} aria-hidden="true" />
              <input
                type="search"
                aria-label="搜索测试案例"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="搜索名称、ID 或说明"
                disabled={running}
              />
            </label>
            <div className="test-case-dialog__list">
              {catalogError && (
                <p className="test-case-dialog__catalog-error" role="alert">
                  {catalogError}
                </p>
              )}
              <button
                type="button"
                className={custom ? "is-selected" : ""}
                aria-pressed={custom}
                onClick={chooseCustom}
                disabled={running}
              >
                <span><FileText size={16} aria-hidden="true" />自定义输入</span>
                <small>输入任意文本或 Markdown</small>
              </button>
              {filteredItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={selectedId === item.id ? "is-selected" : ""}
                  aria-pressed={selectedId === item.id}
                  onClick={() => void loadSelectedCase(item.id)}
                  disabled={running}
                >
                  <span>{item.name}</span>
                  <small>{item.id} · {item.char_count} 字符</small>
                  <small>{item.description}</small>
                </button>
              ))}
              {filteredItems.length === 0 && (
                <p className="test-case-dialog__empty">没有匹配的测试案例</p>
              )}
            </div>
          </aside>

          <section className="test-case-dialog__editor" aria-label="案例内容编辑区">
            <div className="test-case-dialog__editor-heading">
              <div>
                <small>{custom ? "临时文本" : "案例副本"}</small>
                <h3>{selectedName}</h3>
              </div>
              <span>{countCodePoints(text)} 个字符</span>
            </div>
            {loadFailed && (
              <div className="test-case-dialog__error" role="alert">
                <p>案例正文加载失败，请重试或使用自定义输入。</p>
                <button type="button" disabled={running} onClick={() => void loadSelectedCase(selectedId)}>重试</button>
              </div>
            )}
            <textarea
              aria-label="案例正文"
              value={text}
              onChange={(event) => setText(event.target.value)}
              disabled={running || loading}
              placeholder={loading ? "正在加载案例正文…" : "可选：输入材料文本或留空直接对话"}
              rows={18}
            />
          </section>
        </div>

        <footer className="test-case-dialog__footer">
          <button
            type="button"
            onClick={() => originalText !== null && setText(originalText)}
            disabled={running || originalText === null || text === originalText || loading}
          >
            恢复案例原文
          </button>
          {willOverwrite && (
            <p className="test-case-dialog__overwrite" role="status">
              将覆盖输入框现有草稿
            </p>
          )}
          <div>
            <button type="button" onClick={onCancel}>取消</button>
            <button
              type="button"
              className="test-case-dialog__confirm"
              disabled={!canUse}
              onClick={() => {
                if (!canUse) {
                  return;
                }
                onUse({
                  caseId: custom ? null : selectedId,
                  name: selectedName,
                  text,
                  originalText,
                });
              }}
            >
              {willOverwrite ? "覆盖并使用" : "使用此输入"}
            </button>
          </div>
        </footer>
      </section>
    </div>
  );
};
