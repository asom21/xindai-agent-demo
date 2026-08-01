import { useCallback, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";

import { fetchSkillCatalog } from "../services/fetchAgentApi";
import type { SkillMetadata } from "../types";

interface SkillDrawerProps {
  open: boolean;
  onClose: () => void;
}

type CatalogState =
  | { kind: "loading" }
  | { kind: "ready"; items: SkillMetadata[] }
  | { kind: "error" };

const ROLE_LABELS = {
  intent: "意图识别",
  business: "业务处理",
} as const;

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(",");

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

export const SkillDrawer = ({ open, onClose }: SkillDrawerProps) => {
  const [state, setState] = useState<CatalogState>({ kind: "loading" });
  const activeRequest = useRef<{ id: number; controller: AbortController } | null>(null);
  const requestId = useRef(0);
  const dialog = useRef<HTMLElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  const wasOpen = useRef(false);

  const load = useCallback(async () => {
    activeRequest.current?.controller.abort();
    const controller = new AbortController();
    const id = ++requestId.current;
    activeRequest.current = { id, controller };
    setState({ kind: "loading" });
    try {
      const catalog = await fetchSkillCatalog(controller.signal);
      if (!controller.signal.aborted && activeRequest.current?.id === id) {
        setState({ kind: "ready", items: catalog.items });
      }
    } catch (error) {
      if (
        !controller.signal.aborted &&
        activeRequest.current?.id === id &&
        !isAbortError(error)
      ) {
        setState({ kind: "error" });
      }
    } finally {
      if (activeRequest.current?.id === id) {
        activeRequest.current = null;
      }
    }
  }, []);

  useEffect(() => {
    if (open) {
      previousFocus.current = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
      void load();
      requestAnimationFrame(() => closeButton.current?.focus());
    } else {
      activeRequest.current?.controller.abort();
      requestId.current += 1;
      if (wasOpen.current) {
        previousFocus.current?.focus();
      }
    }
    wasOpen.current = open;
    return () => {
      activeRequest.current?.controller.abort();
    };
  }, [load, open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !dialog.current) {
        return;
      }
      const focusable = Array.from(
        dialog.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      ).filter((element) => {
        const style = window.getComputedStyle(element);
        return (
          !element.hidden &&
          !element.closest('[hidden], [aria-hidden="true"]') &&
          element.getAttribute("aria-disabled") !== "true" &&
          style.display !== "none" &&
          style.visibility !== "hidden"
        );
      });
      const first = focusable[0];
      const last = focusable.at(-1);
      if (!first || !last) {
        event.preventDefault();
        dialog.current.focus();
        return;
      }
      const active = document.activeElement;
      if (event.shiftKey && (active === first || !dialog.current.contains(active))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !dialog.current.contains(active))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [onClose, open]);

  if (!open) {
    return null;
  }

  return (
    <div className="skill-drawer-overlay" onClick={onClose}>
      <aside
        ref={dialog}
        className="skill-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="skill-drawer-title"
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="skill-drawer__header">
          <div>
            <p>只读能力目录</p>
            <h2 id="skill-drawer-title">可用 Skill</h2>
          </div>
          <button ref={closeButton} type="button" onClick={onClose} aria-label="关闭 Skill 面板">
            <X size={20} aria-hidden="true" />
          </button>
        </header>

        <div className="skill-drawer__body">
          {state.kind === "loading" && <p role="status">正在加载 Skill…</p>}
          {state.kind === "error" && (
            <div className="skill-drawer__feedback">
              <p role="alert">Skill 列表加载失败，请稍后重试。</p>
              <button type="button" onClick={() => void load()}>重试</button>
            </div>
          )}
          {state.kind === "ready" && state.items.length === 0 && (
            <p className="skill-drawer__empty">暂无可展示的 Skill</p>
          )}
          {state.kind === "ready" && state.items.map((item) => (
            <article className="skill-item" data-testid="skill-item" key={item.id}>
              <div className="skill-item__topline">
                <h3>{item.id}</h3>
                <span>{item.enabled ? "已启用" : "不可用"}</span>
              </div>
              <p>{item.description}</p>
              <dl>
                <div>
                  <dt>角色</dt>
                  <dd>{ROLE_LABELS[item.role]} · {item.role}</dd>
                </div>
                <div>
                  <dt>材料类型</dt>
                  <dd>{item.material_types.length > 0 ? item.material_types.join("、") : "未声明"}</dd>
                </div>
                <div>
                  <dt>版本指纹</dt>
                  <dd><code>{item.content_hash.slice(0, 12)}</code></dd>
                </div>
              </dl>
            </article>
          ))}
        </div>
      </aside>
    </div>
  );
};
